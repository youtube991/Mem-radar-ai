"""GeckoTerminal public new-pool adapter (read-only)."""

from collections.abc import Callable
from datetime import UTC, datetime

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://api.geckoterminal.com/api/v2"


def fetch_new_pools(
    network: str = "solana",
    limit: int = 20,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    if not network or not network.replace("-", "").isalnum():
        raise ValueError("invalid network slug")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    payload = transport(f"{BASE_URL}/networks/{network}/new_pools", {"include": "base_token,quote_token,dex"})
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise TypeError("unexpected GeckoTerminal response")
    included = payload.get("included") or []
    tokens = {
        item.get("id"): item.get("attributes", {})
        for item in included
        if isinstance(item, dict) and item.get("type") == "token"
    }
    now = datetime.now(UTC)
    candidates = []
    for pool in payload["data"][:limit]:
        if not isinstance(pool, dict):
            continue
        attrs = pool.get("attributes") or {}
        rel = pool.get("relationships") or {}
        base_id = ((rel.get("base_token") or {}).get("data") or {}).get("id")
        token = tokens.get(base_id, {})
        address = token.get("address")
        if not address:
            continue
        candidates.append({
            "chain": network,
            "address": address,
            "symbol": token.get("symbol"),
            "name": token.get("name"),
            "source": "geckoterminal",
            "pool_address": attrs.get("address"),
            "pool_created_at": attrs.get("pool_created_at"),
            "price_usd": attrs.get("base_token_price_usd"),
            "liquidity_usd": attrs.get("reserve_in_usd"),
            "volume_24h_usd": (attrs.get("volume_usd") or {}).get("h24"),
            "transactions_1h": (attrs.get("transactions") or {}).get("h1") or {},
            "observed_at": now.isoformat(),
        })
    return ModuleResult(
        module="provider_geckoterminal",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=tuple(candidates),
        warnings=() if candidates else ("No token addresses were present in the returned new-pool page.",),
    )
