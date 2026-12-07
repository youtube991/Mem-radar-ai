"""Optional GoPlus read-only token security adapter.

The provider is disabled unless GOPLUS_ACCESS_TOKEN is configured. It never
signs or submits transactions. Third-party LP-holder data is reported as
context; an unlocked share can fail the LP check, but top-holder coverage alone
is not promoted to proof that every liquidity pool is locked.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

SOLANA_URL = "https://api.gopluslabs.io/api/v1/solana/token_security"
EVM_URL = "https://api.gopluslabs.io/api/v1/token_security"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
EVM_CHAINS = {
    "eth": "1",
    "ethereum": "1",
    "bsc": "56",
    "bnb": "56",
    "base": "8453",
}


def _token(access_token: str | None) -> str:
    value = access_token or os.getenv("GOPLUS_ACCESS_TOKEN", "")
    if not value.strip():
        raise ValueError("GOPLUS_ACCESS_TOKEN is not configured")
    return value.strip()


def _solana_mint(value: str) -> bool:
    return (
        isinstance(value, str)
        and 32 <= len(value) <= 44
        and all(char in BASE58 for char in value)
    )


def _flag(value: Any) -> bool | None:
    if value in (1, "1", True):
        return True
    if value in (0, "0", False):
        return False
    return None


def _fraction(value: Any, field: str) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not isfinite(parsed) or not 0 <= parsed <= 1:
        raise ValueError(f"{field} must be between 0 and 1")
    return parsed


def _expiry(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if isfinite(value) and value > 0 else None
    if isinstance(value, str):
        if value.isdigit():
            return float(value)
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return None
        return parsed.timestamp()
    return None


def _lp_holder_evidence(
    lp_holders: Any,
    lp_holder_count: Any,
    is_in_dex: bool | None,
) -> dict[str, Any]:
    if not isinstance(lp_holders, list) or not lp_holders:
        return {
            "lp_locked": None,
            "lp_lock_scope": "incomplete_or_unverified",
            "lp_locked_pct_reported": None,
            "lp_holder_coverage_pct": None,
            "lp_unlocked_pct_reported": None,
            "lp_unresolved_pct_reported": None,
            "lp_holder_evidence_count": 0,
        }

    now = datetime.now(UTC).timestamp()
    total_pct = 0.0
    locked_pct = 0.0
    unlocked_pct = 0.0
    unresolved_pct = 0.0
    valid_count = 0

    for holder in lp_holders[:10]:
        if not isinstance(holder, dict):
            continue
        fraction = _fraction(holder.get("percent"), "lp_holders.percent")
        locked = _flag(holder.get("is_locked"))
        if fraction is None or locked is None:
            continue
        valid_count += 1
        total_pct += fraction
        if not locked:
            unlocked_pct += fraction
            continue

        details = holder.get("locked_detail")
        if not isinstance(details, list) or not details:
            tag = str(holder.get("tag") or "").lower()
            if "burn" in tag or "dead" in tag:
                locked_pct += fraction
            else:
                unresolved_pct += fraction
            continue

        balance = holder.get("balance")
        try:
            balance_value = float(balance)
        except (TypeError, ValueError):
            balance_value = 0.0
        if not isfinite(balance_value) or balance_value <= 0:
            unresolved_pct += fraction
            continue

        active_locked_amount = 0.0
        for detail in details:
            if not isinstance(detail, dict):
                continue
            end_time = _expiry(detail.get("end_time"))
            if end_time is None or end_time <= now:
                continue
            try:
                amount = float(detail.get("amount"))
            except (TypeError, ValueError):
                continue
            if isfinite(amount) and amount > 0:
                active_locked_amount += amount
        locked_ratio = min(1.0, active_locked_amount / balance_value)
        locked_pct += fraction * locked_ratio
        unlocked_pct += fraction * (1.0 - locked_ratio)

    try:
        holder_count = int(lp_holder_count)
    except (TypeError, ValueError):
        holder_count = None
    complete_sample = (
        holder_count is not None
        and 0 < holder_count <= 10
        and valid_count == min(holder_count, len(lp_holders))
        and total_pct >= 0.999
    )
    if unlocked_pct > 0:
        lp_locked: bool | None = False
        scope = "largest_main_pool_has_reported_unlocked_share"
    elif (
        is_in_dex is True
        and complete_sample
        and locked_pct >= 0.999
        and unresolved_pct == 0
    ):
        lp_locked = True
        scope = "largest_main_pool_all_reported_holders_locked"
    else:
        lp_locked = None
        scope = "incomplete_or_unverified"

    return {
        "lp_locked": lp_locked,
        "lp_lock_scope": scope,
        "lp_locked_pct_reported": round(locked_pct * 100, 4),
        "lp_holder_coverage_pct": round(total_pct * 100, 4),
        "lp_unlocked_pct_reported": round(unlocked_pct * 100, 4),
        "lp_unresolved_pct_reported": round(unresolved_pct * 100, 4),
        "lp_holder_evidence_count": valid_count,
    }

def _unwrap_result(payload: Any, address: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise TypeError("GoPlus response must be an object")
    if str(payload.get("code")) != "1":
        raise RuntimeError("GoPlus returned an unsuccessful response")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise TypeError("GoPlus result must be an object")
    token = result.get(address) or result.get(address.lower()) or result
    if not isinstance(token, dict):
        raise TypeError("GoPlus token result must be an object")
    return token


def _normalized_item(
    chain: str,
    address: str,
    token: dict[str, Any],
) -> dict[str, Any]:
    retrieved_at = datetime.now(UTC).isoformat()
    is_in_dex = _flag(token.get("is_in_dex"))
    lp = _lp_holder_evidence(token.get("lp_holders"), token.get("lp_holder_count"), is_in_dex)
    sell_tax = _fraction(token.get("sell_tax"), "sell_tax")
    honeypot = _flag(token.get("is_honeypot"))
    cannot_sell_all = _flag(token.get("cannot_sell_all"))
    sell_enabled = (
        True
        if honeypot is False and cannot_sell_all is False and sell_tax is not None and sell_tax < 1
        else False
        if honeypot is True or cannot_sell_all is True or sell_tax == 1
        else None
    )
    holders = token.get("holders")
    top_holder_pct = None
    if isinstance(holders, list):
        values = [
            value for value in (
                _fraction(holder.get("percent"), "holders.percent")
                for holder in holders[:10] if isinstance(holder, dict)
            )
            if value is not None
        ]
        if values:
            top_holder_pct = max(values) * 100

    mintable = token.get("mintable")
    freezable = token.get("freezable")
    mint_authority_present = _flag(mintable.get("status")) if isinstance(mintable, dict) else None
    freeze_authority_present = _flag(freezable.get("status")) if isinstance(freezable, dict) else None
    creator_pct = _fraction(token.get("creator_percent"), "creator_percent")
    evm_flag_names = (
        "hidden_owner",
        "owner_change_balance",
        "selfdestruct",
        "external_call",
        "is_blacklisted",
        "transfer_pausable",
        "cannot_buy",
        "trading_cooldown",
        "anti_whale_modifiable",
        "slippage_modifiable",
        "is_proxy",
        "is_open_source",
    )
    evm_contract_flags = {
        name: _flag(token.get(name))
        for name in evm_flag_names
        if token.get(name) is not None
    }
    evidence = {
        "evm_contract_flags": evm_contract_flags,
        "honeypot": honeypot,
        "sell_enabled": sell_enabled,
        "mint_authority_present": mint_authority_present,
        "freeze_authority_present": freeze_authority_present,
        "lp_locked": lp["lp_locked"],
        "top_holder_pct": top_holder_pct,
        "deployer_pct": creator_pct * 100 if creator_pct is not None else None,
        "sell_tax_pct": sell_tax * 100 if sell_tax is not None else None,
    }
    return {
        "chain": chain,
        "address": address,
        "security_evidence": evidence,
        "goplus_retrieved_at": retrieved_at,
        "goplus_is_in_dex": is_in_dex,
        "goplus_lp_lock_scope": lp["lp_lock_scope"],
        "goplus_lp_locked_pct_reported": lp["lp_locked_pct_reported"],
        "goplus_lp_holder_coverage_pct": lp["lp_holder_coverage_pct"],
        "goplus_lp_unlocked_pct_reported": lp["lp_unlocked_pct_reported"],
        "goplus_lp_unresolved_pct_reported": lp["lp_unresolved_pct_reported"],
        "goplus_lp_holder_evidence_count": lp["lp_holder_evidence_count"],
        "goplus_default_account_state": token.get("default_account_state"),
        "goplus_non_transferable": _flag(token.get("non_transferable")),
        "goplus_transfer_fee": token.get("transfer_fee"),
        "goplus_transfer_hook": token.get("transfer_hook"),
        "goplus_metadata_mutable": token.get("metadata_mutable"),
        "goplus_transfer_fee_upgradable": token.get("transfer_fee_upgradable"),
        "goplus_transfer_hook_upgradable": token.get("transfer_hook_upgradable"),
        "security_evidence_sources": {
            "goplus": {
                "provider": "GoPlus Security",
                "retrieved_at": retrieved_at,
                "scope": "third-party token security and top LP-holder sample",
            },
        },
    }


def fetch_solana_token_security(
    mint: str,
    access_token: str | None = None,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    if not _solana_mint(mint):
        raise ValueError("mint must be a valid-looking Solana base58 address")
    token = _token(access_token)
    payload = transport(
        SOLANA_URL,
        {"contract_addresses": mint},
        headers={"Authorization": token if token.lower().startswith("bearer ") else f"Bearer {token}"},
    )
    item = _normalized_item("solana", mint, _unwrap_result(payload, mint))
    return ModuleResult(
        module="provider_goplus_solana",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=(item,),
        warnings=(
            "GoPlus LP evidence covers the largest reported pool only; secondary pools are outside this lock check.",
        ) if item["security_evidence"]["lp_locked"] is True else (
            "GoPlus could not establish a complete active LP lock for the largest reported pool.",
        ) if item["security_evidence"]["lp_locked"] is None else (),
    )


def fetch_evm_token_security(
    chain: str,
    address: str,
    access_token: str | None = None,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    chain_key = chain.lower()
    chain_id = EVM_CHAINS.get(chain_key)
    if chain_id is None:
        raise ValueError("unsupported GoPlus EVM chain")
    if (
        not isinstance(address, str)
        or len(address) != 42
        or not address.startswith("0x")
        or any(char not in "0123456789abcdefABCDEF" for char in address[2:])
    ):
        raise ValueError("address must be a 20-byte EVM hex address")
    token = _token(access_token)
    payload = transport(
        f"{EVM_URL}/{chain_id}",
        {"contract_addresses": address.lower()},
        headers={"Authorization": token if token.lower().startswith("bearer ") else f"Bearer {token}"},
    )
    item = _normalized_item(chain_key, address, _unwrap_result(payload, address.lower()))
    return ModuleResult(
        module="provider_goplus_evm",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=(item,),
        warnings=(
            "GoPlus LP evidence covers the largest reported pool only; secondary pools are outside this lock check.",
        ) if item["security_evidence"]["lp_locked"] is True else (
            "GoPlus could not establish a complete active LP lock for the largest reported pool.",
        ) if item["security_evidence"]["lp_locked"] is None else (),
    )
