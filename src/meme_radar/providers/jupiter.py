"""Jupiter Solana recent-token adapter (read-only)."""

from collections.abc import Callable
from datetime import datetime, timezone

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://api.jup.ag/tokens/v2"


def fetch_recent_tokens(transport: Callable[..., object] = get_json) -> ModuleResult:
    payload = transport(f"{BASE_URL}/recent")
    if not isinstance(payload, list):
        raise ValueError("unexpected Jupiter recent-token response")
    now = datetime.now(timezone.utc).isoformat()
    candidates = []
    for token in payload:
        if not isinstance(token, dict) or not token.get("id"):
            continue
        candidates.append({
            "chain": "solana",
            "address": token["id"],
            "symbol": token.get("symbol"),
            "name": token.get("name"),
            "source": "jupiter",
            "price_usd": token.get("usdPrice"),
            "market_cap_usd": token.get("mcap"),
            "liquidity_usd": token.get("liquidity"),
            "holder_count": token.get("holderCount"),
            "organic_score": token.get("organicScore"),
            "is_verified": token.get("isVerified"),
            "audit": token.get("audit") or {},
            "stats_24h": token.get("stats24h") or {},
            "observed_at": now,
        })
    return ModuleResult(
        module="provider_jupiter",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=tuple(candidates),
        warnings=() if candidates else ("Jupiter returned no recent tokens.",),
    )
