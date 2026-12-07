"""Four.meme BNB Chain read-only token-list adapter."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://four.meme/meme-api/v1/public/token/search"


def fetch_token_page(
    page_index: int = 1,
    page_size: int = 30,
    transport: Callable[..., object] | None = None,
) -> ModuleResult:
    if page_index < 1 or not 1 <= page_size <= 100:
        raise ValueError("invalid page index or size")
    # Four.meme documents this public POST route; injected transport keeps tests offline.
    if transport is None:
        raise RuntimeError("Four.meme POST transport is not configured")
    payload = transport(BASE_URL, {"pageIndex": page_index, "pageSize": page_size, "type": "NEW"})
    if not isinstance(payload, dict):
        raise ValueError("unexpected Four.meme response")
    data: Any = payload.get("data")
    if isinstance(data, dict):
        data = data.get("list") or data.get("records") or []
    if not isinstance(data, list):
        raise ValueError("unexpected Four.meme token-list payload")
    now = datetime.now(timezone.utc).isoformat()
    candidates = []
    for token in data:
        if not isinstance(token, dict):
            continue
        address = token.get("tokenAddress") or token.get("address")
        if not address:
            continue
        candidates.append({
            "chain": "bsc",
            "address": address,
            "symbol": token.get("shortName") or token.get("symbol"),
            "name": token.get("name") or token.get("tokenName"),
            "source": "fourmeme",
            "market_cap_usd": token.get("marketCap"),
            "price_usd": token.get("price"),
            "volume_24h_usd": token.get("volume24h"),
            "holder_count": token.get("holders"),
            "observed_at": now,
        })
    return ModuleResult(
        module="provider_fourmeme",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=tuple(candidates),
        warnings=() if candidates else ("Four.meme returned no token records.",),
    )
