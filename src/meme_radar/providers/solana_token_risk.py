"""Read-only Solana mint authority and token-holder evidence adapter."""

from __future__ import annotations

import base64
import os
from collections import defaultdict
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.pumpfun_rpc import DEFAULT_RPC_URL, _rpc
from meme_radar.providers.token2022 import decode_mint_extensions

TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
SUPPORTED_TOKEN_PROGRAMS = {TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID}


def _b58(data: bytes) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    zeros = next((index for index, byte in enumerate(data) if byte != 0), len(data))
    number = int.from_bytes(data, "big")
    result = ""
    while number:
        number, rem = divmod(number, 58)
        result = alphabet[rem] + result
    return "1" * zeros + result


def _account_bytes(account: Any) -> bytes | None:
    if not isinstance(account, dict):
        return None
    data = account.get("data")
    if not isinstance(data, list) or len(data) < 2 or data[0] != "base64" or not isinstance(data[1], str):
        return None
    try:
        return base64.b64decode(data[1], validate=True)
    except (ValueError, TypeError):
        return None


def _coption_pubkey(data: bytes, offset: int) -> str | None:
    if len(data) < offset + 36:
        raise ValueError("Solana mint account data is truncated")
    option = int.from_bytes(data[offset:offset + 4], "little")
    if option == 0:
        return None
    if option != 1:
        raise ValueError("Solana mint authority option is invalid")
    return _b58(data[offset + 4:offset + 36])


def inspect_solana_token(
    mint: str,
    creator: str | None = None,
    rpc_url: str | None = None,
    transport=None,
) -> ModuleResult:
    """Fetch public mint/holder data; honeypot and LP-lock checks remain unknown."""
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is required")
    endpoint = rpc_url or os.getenv("SOLANA_RPC_URL") or DEFAULT_RPC_URL
    rpc_transport = transport
    if rpc_transport is None:
        from meme_radar.providers.http import post_json
        rpc_transport = post_json

    mint_info = _rpc(
        endpoint, "getAccountInfo",
        [mint, {"encoding": "base64", "commitment": "confirmed"}],
        rpc_transport,
    )
    mint_account = (mint_info or {}).get("value") if isinstance(mint_info, dict) else None
    mint_data = _account_bytes(mint_account)
    if mint_data is None or len(mint_data) < 82:
        raise ValueError("Token mint account is missing or has an unsupported layout")
    token_program = mint_account.get("owner")
    if token_program not in SUPPORTED_TOKEN_PROGRAMS:
        raise ValueError("Token mint is not owned by SPL Token or Token-2022")
    is_token_2022 = token_program == TOKEN_2022_PROGRAM_ID
    # Token-2022 keeps the first 82 mint bytes compatible with SPL Token.
    # Decode its TLV extension area conservatively; unknown/sensitive extensions
    # remain explicitly unreviewed and never count as a positive sellability check.
    token_2022_extension_report = decode_mint_extensions(mint_data) if is_token_2022 else None

    mint_authority = _coption_pubkey(mint_data, 0)
    supply = int.from_bytes(mint_data[36:44], "little")
    decimals = mint_data[44]
    freeze_authority = _coption_pubkey(mint_data, 46)

    largest_result = _rpc(
        endpoint, "getTokenLargestAccounts",
        [mint, {"commitment": "confirmed"}],
        rpc_transport,
    )
    largest = (largest_result or {}).get("value", []) if isinstance(largest_result, dict) else []
    account_addresses = [
        row.get("address") for row in largest
        if isinstance(row, dict) and isinstance(row.get("address"), str)
    ][:20]
    accounts_by_owner: dict[str, int] = defaultdict(int)
    if account_addresses:
        details = _rpc(
            endpoint, "getMultipleAccounts",
            [account_addresses, {"encoding": "base64", "commitment": "confirmed"}],
            rpc_transport,
        )
        values = (details or {}).get("value", []) if isinstance(details, dict) else []
        for account in values:
            raw = _account_bytes(account)
            if raw is None or len(raw) < 72:
                continue
            owner = _b58(raw[32:64])
            amount = int.from_bytes(raw[64:72], "little")
            accounts_by_owner[owner] += amount

    largest_holder_wallet, largest_owner_raw = max(
        accounts_by_owner.items(),
        key=lambda item: item[1],
        default=(None, 0),
    )
    top_holder_pct = largest_owner_raw / supply * 100 if supply else None
    top_20_pct = sum(accounts_by_owner.values()) / supply * 100 if supply else None

    deployer_pct = None
    if creator:
        creator_result = _rpc(
            endpoint, "getTokenAccountsByOwner",
            [creator, {"mint": mint}, {"encoding": "jsonParsed", "commitment": "confirmed"}],
            rpc_transport,
        )
        rows = (creator_result or {}).get("value", []) if isinstance(creator_result, dict) else []
        creator_amount = 0
        for row in rows:
            try:
                amount = row["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"]
                creator_amount += int(amount)
            except (KeyError, TypeError, ValueError):
                continue
        deployer_pct = creator_amount / supply * 100 if supply else None

    evidence = {
        "honeypot": None,
        "sell_enabled": None,
        "mint_authority_present": mint_authority is not None,
        "freeze_authority_present": freeze_authority is not None,
        "lp_locked": None,
        "top_holder_pct": top_holder_pct,
        "deployer_pct": deployer_pct,
        "sell_tax_pct": None,
    }
    return ModuleResult(
        module="solana_token_risk",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "chain": "solana",
            "address": mint,
            "security_evidence": evidence,
            "mint_authority": mint_authority,
            "freeze_authority": freeze_authority,
            "token_supply_raw": supply,
            "token_program": token_program,
            "token_2022_extensions_present": bool(token_2022_extension_report and token_2022_extension_report["extensions_present"]),
            "token_2022_extensions_reviewed": token_2022_extension_report["extensions_reviewed"] if token_2022_extension_report else None,
            "token_2022_extension_report": token_2022_extension_report,
            "token_decimals": decimals,
            "top_holder_pct": round(top_holder_pct, 4) if top_holder_pct is not None else None,
            "top_20_holders_pct": round(top_20_pct, 4) if top_20_pct is not None else None,
            "deployer_pct": round(deployer_pct, 4) if deployer_pct is not None else None,
            "holder_sample_count": len(accounts_by_owner),
            "largest_holder_wallet": largest_holder_wallet,
            "largest_holder_token_amount_raw": largest_owner_raw if largest_holder_wallet else None,
            "holder_sample_scope": "largest 20 token accounts; owner wallets aggregated",
            "risk_scope": "mint authorities and sampled holders only; not a honeypot or LP-lock audit",
        },),
        warnings=(
            (token_2022_extension_report.get("parse_warning") or "Token-2022 extension review is incomplete.",)
            if token_2022_extension_report
            and token_2022_extension_report.get("extensions_present")
            and not token_2022_extension_report.get("extensions_reviewed") else ()
        ),
    )
