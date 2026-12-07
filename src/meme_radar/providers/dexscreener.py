"""Read-only DexScreener token-pair lookup for later performance observations."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://api.dexscreener.com/token-pairs/v1"
CHAIN_IDS = {
    "solana": "solana",
    "eth": "ethereum",
    "ethereum": "ethereum",
    "bsc": "bsc",
    "bnb": "bsc",
    "base": "base",
}


def _number(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return parsed


def fetch_token_quote(
    chain: str,
    address: str,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    """Fetch the highest-liquidity pair quote for one token address."""
    chain_id = CHAIN_IDS.get(str(chain).lower())
    if chain_id is None:
        raise ValueError("unsupported DexScreener chain")
    if not isinstance(address, str) or not address.strip() or len(address) > 128:
        raise ValueError("token address is required")

    payload = transport(f"{BASE_URL}/{chain_id}/{address}")
    if not isinstance(payload, list):
        raise TypeError("DexScreener token-pairs response must be a list")

    candidates: list[tuple[float, dict[str, Any]]] = []
    for pair in payload[:100]:
        if not isinstance(pair, dict):
            continue
        base = pair.get("baseToken") or {}
        quote = pair.get("quoteToken") or {}
        if not isinstance(base, dict) or not isinstance(quote, dict):
            continue
        base_address = str(base.get("address") or "").lower()
        quote_address = str(quote.get("address") or "").lower()
        requested = address.lower()
        price_base_usd = _number(pair.get("priceUsd"), "priceUsd")
        if price_base_usd is None or price_base_usd <= 0:
            continue
        if base_address == requested:
            token_price_usd = price_base_usd
            token = base
        elif quote_address == requested:
            price_native = _number(pair.get("priceNative"), "priceNative")
            if price_native is None or price_native <= 0:
                continue
            token_price_usd = price_base_usd / price_native
            token = quote
        else:
            continue

        liquidity = pair.get("liquidity") or {}
        volume = pair.get("volume") or {}
        txns = pair.get("txns") or {}
        if not isinstance(liquidity, dict):
            liquidity = {}
        if not isinstance(volume, dict):
            volume = {}
        if not isinstance(txns, dict):
            txns = {}
        liquidity_usd = _number(liquidity.get("usd"), "liquidity.usd")
        candidates.append((liquidity_usd or 0.0, {
            "chain": chain_id,
            "address": address,
            "symbol": token.get("symbol"),
            "name": token.get("name"),
            "price_usd": token_price_usd,
            "liquidity_usd": liquidity_usd,
            "volume_24h_usd": _number(volume.get("h24"), "volume.h24"),
            "market_cap_usd": _number(pair.get("marketCap"), "marketCap"),
            "fdv_usd": _number(pair.get("fdv"), "fdv"),
            "transactions_1h": txns.get("h1"),
            "pool_address": pair.get("pairAddress"),
            "pool_created_at": (
                datetime.fromtimestamp(float(pair["pairCreatedAt"]) / 1000, UTC).isoformat()
                if isinstance(pair.get("pairCreatedAt"), (int, float))
                and not isinstance(pair.get("pairCreatedAt"), bool)
                and pair["pairCreatedAt"] > 0
                else None
            ),
            "dex_id": pair.get("dexId"),
            "url": pair.get("url"),
        }))

    if not candidates:
        return ModuleResult(
            module="provider_dexscreener_token_quote",
            contract_version=CONTRACT_VERSION,
            ok=True,
            warnings=("DexScreener returned no usable price pair for this token.",),
        )

    _, best = max(candidates, key=lambda item: item[0])
    observed_at = datetime.now(UTC).isoformat()
    best.update({
        "source": "dexscreener",
        "observed_at": observed_at,
        "market_data_observed_at": observed_at,
        "market_data_source": "dexscreener",
        "provider_cache_hint_seconds": 60,
    })
    return ModuleResult(
        module="provider_dexscreener_token_quote",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=(best,),
        warnings=(
            "DexScreener quote is a public aggregator snapshot; verify liquidity and executable price separately.",
        ),
    )
