"""Read-only Jupiter quote adapter for Solana token-to-SOL route availability.

A quote is not an executed or simulated sale. This adapter never requests a
taker wallet, transaction, signature, or execution endpoint.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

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
