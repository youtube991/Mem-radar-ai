"""Read-only Jupiter quote and unsigned Solana sell-simulation adapters.

The quote helper never requests a taker. The simulation helper uses a public
on-chain holder address and Solana RPC simulateTransaction with signature
verification disabled; it never requests a private key or broadcasts a tx.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json, post_json
from meme_radar.providers.pumpfun_rpc import DEFAULT_RPC_URL, _rpc

ORDER_URL = "https://api.jup.ag/swap/v2/order"
SOL_MINT = "So11111111111111111111111111111111111111112"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _valid_mint(value: str) -> bool:
    return (
        isinstance(value, str)
        and 32 <= len(value) <= 44
        and all(char in BASE58 for char in value)
    )


def fetch_jupiter_sell_route(
    mint: str,
    amount_raw: int,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    """Quote token -> SOL without a wallet or transaction."""
    if not _valid_mint(mint):
        raise ValueError("mint must be a valid-looking Solana base58 address")
    if isinstance(amount_raw, bool) or not isinstance(amount_raw, int) or amount_raw <= 0:
        raise ValueError("amount_raw must be a positive integer")
    payload = transport(
        ORDER_URL,
        {
            "inputMint": mint,
            "outputMint": SOL_MINT,
            "amount": str(amount_raw),
        },
    )
    if not isinstance(payload, dict):
        raise TypeError("unexpected Jupiter order response")

    out_amount_raw = payload.get("outAmount")
    route_available = False
    if out_amount_raw is not None:
        try:
            route_available = int(out_amount_raw) > 0
        except (TypeError, ValueError) as exc:
            raise ValueError("Jupiter returned an invalid outAmount") from exc
    price_impact = payload.get("priceImpactPct")
    if price_impact is not None:
        if isinstance(price_impact, bool):
            raise ValueError("Jupiter priceImpactPct must be numeric")
        try:
            price_impact = float(price_impact)
        except (TypeError, ValueError) as exc:
            raise ValueError("Jupiter priceImpactPct must be numeric") from exc
        if not isfinite(price_impact) or price_impact < 0:
            raise ValueError("Jupiter priceImpactPct must be finite and non-negative")

    retrieved_at = datetime.now(UTC).isoformat()
    return ModuleResult(
        module="provider_jupiter_sell_route",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "chain": "solana",
            "address": mint,
            "jupiter_sell_route_available": route_available,
            "jupiter_sell_quote_out_amount_raw": str(out_amount_raw) if out_amount_raw is not None else None,
            "jupiter_sell_quote_price_impact_pct": price_impact,
            "jupiter_sell_quote_router": payload.get("router"),
            "jupiter_sell_quote_fee_bps": payload.get("feeBps"),
            "jupiter_sell_quote_retrieved_at": retrieved_at,
            "jupiter_sell_quote_amount_raw": amount_raw,
            "jupiter_sell_quote_source": "jupiter swap v2 order; quote-only; no taker",
            "security_evidence": {
                # A route quote is useful liquidity evidence, but it is not an
                # executed sell simulation and cannot prove sell_enabled=True.
                "sell_enabled": None,
            },
        },),
        warnings=(
            "A Jupiter route quote does not prove an actual token sale will execute; sellability remains unconfirmed.",
        ) if route_available else (
            "Jupiter returned no positive token-to-SOL route quote for the probe amount; this alone does not prove a honeypot.",
        ),
    )


def _token_balance_map(rows: object, mint: str, taker: str) -> dict[int, int]:
    if not isinstance(rows, list):
        return {}
    balances: dict[int, int] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("mint") != mint:
            continue
        owner = row.get("owner")
        if owner is not None and owner != taker:
            continue
        index = row.get("accountIndex")
        amount = (row.get("uiTokenAmount") or {}).get("amount")
        if isinstance(index, bool) or not isinstance(index, int):
            continue
        try:
            raw_amount = int(amount)
        except (TypeError, ValueError):
            continue
        if raw_amount >= 0:
            balances[index] = raw_amount
    return balances


def fetch_jupiter_sell_simulation(
    mint: str,
    amount_raw: int,
    taker: str,
    rpc_url: str | None = None,
    transport: Callable[..., object] = get_json,
    rpc_transport: Callable[..., object] = post_json,
) -> ModuleResult:
    """Build an unsigned Jupiter sell transaction and simulate it read-only.

    The taker is a public on-chain holder address, not a connected user wallet.
    No private key is requested or used. RPC simulation disables signature
    verification and replaces the recent blockhash; the transaction is never
    signed, submitted, or broadcast.
    """
    if not _valid_mint(mint):
        raise ValueError("mint must be a valid-looking Solana base58 address")
    if not _valid_mint(taker):
        raise ValueError("taker must be a valid-looking Solana public address")
    if isinstance(amount_raw, bool) or not isinstance(amount_raw, int) or amount_raw <= 0:
        raise ValueError("amount_raw must be a positive integer")

    order = transport(
        ORDER_URL,
        {
            "inputMint": mint,
            "outputMint": SOL_MINT,
            "amount": str(amount_raw),
            "taker": taker,
        },
    )
    if not isinstance(order, dict):
        raise TypeError("unexpected Jupiter order response")
    retrieved_at = datetime.now(UTC).isoformat()
    transaction = order.get("transaction")
    out_amount = order.get("outAmount")
    try:
        quote_available = out_amount is not None and int(out_amount) > 0
    except (TypeError, ValueError) as exc:
        raise ValueError("Jupiter returned an invalid outAmount") from exc

    status = "inconclusive"
    simulation_error = None
    sell_enabled = None
    simulation_success = None
    if not quote_available:
        status = "no_route"
    elif not isinstance(transaction, str) or not transaction:
        status = "transaction_unavailable"
    else:
        endpoint = rpc_url or os.getenv("SOLANA_RPC_URL") or DEFAULT_RPC_URL
        simulated = _rpc(
            endpoint,
            "simulateTransaction",
            [
                transaction,
                {
                    "encoding": "base64",
                    "commitment": "confirmed",
                    "sigVerify": False,
                    "replaceRecentBlockhash": True,
                    "innerInstructions": True,
                },
            ],
            rpc_transport,
        )
        value = simulated.get("value") if isinstance(simulated, dict) else None
        if not isinstance(value, dict):
            raise TypeError("Solana simulation returned an invalid result")
        error = value.get("err")
        if error is not None:
            status = "failed"
            simulation_error = str(error)[:500]
        else:
            pre = _token_balance_map(value.get("preTokenBalances"), mint, taker)
            post = _token_balance_map(value.get("postTokenBalances"), mint, taker)
            if pre and any(before > post.get(index, 0) for index, before in pre.items()):
                status = "passed"
                sell_enabled = True
                simulation_success = True
            else:
                status = "inconclusive"

    item = {
        "chain": "solana",
        "address": mint,
        "jupiter_sell_route_available": quote_available,
        "jupiter_sell_quote_out_amount_raw": str(out_amount) if out_amount is not None else None,
        "jupiter_sell_quote_router": order.get("router"),
        "jupiter_sell_quote_fee_bps": order.get("feeBps"),
        "jupiter_sell_simulation_status": status,
        "jupiter_sell_simulation_success": simulation_success,
        "jupiter_sell_simulation_error": simulation_error,
        "jupiter_sell_simulation_taker": taker,
        "jupiter_sell_simulation_amount_raw": amount_raw,
        "jupiter_sell_simulation_retrieved_at": retrieved_at,
        "jupiter_sell_simulation_source": "Jupiter unsigned order + Solana simulateTransaction; sigVerify=false; never submitted",
        "security_evidence": {
            "sell_enabled": sell_enabled,
            "sell_simulation_success": simulation_success,
        },
        "security_evidence_sources": {
            "jupiter_sell_simulation": {
                "provider": "Jupiter Swap API v2 + Solana RPC",
                "retrieved_at": retrieved_at,
                "scope": "one public holder address and one probe amount",
            },
        },
    }
    warnings = (
        ("A simulated sale succeeded for one public holder and probe amount; this is not a guarantee for all wallets.",)
        if status == "passed" else
        ("The Jupiter/Solana sell simulation did not confirm a sale; sellability remains unknown.",)
    )
    return ModuleResult(
        module="provider_jupiter_sell_simulation",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=(item,),
        warnings=warnings,
    )
