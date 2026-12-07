"""Provider-neutral market quote normalization and validation.

No HTTP calls, ranking, security verdicts or trading actions belong here.
Provider-specific adapters implement MarketDataProvider separately.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
from typing import Any, Protocol

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult


class MarketDataProvider(Protocol):
    name: str

    def fetch_quotes(self, chain: str, token_addresses: list[str]) -> Iterable[dict[str, Any]]:
        """Fetch normalized-or-raw quotes; adapters must enforce timeouts."""


@dataclass(frozen=True, slots=True)
class MarketQuote:
    chain: str
    token_address: str
    price_usd: float
    liquidity_usd: float | None
    volume_24h_usd: float | None
    market_cap_usd: float | None
    observed_at: datetime
    source: str
    pool_address: str | None = None


def _number(value: Any, field: str, *, required: bool = False) -> float | None:
    if value is None or value == "":
        if required:
            raise ValueError(f"{field} is required")
        return None
    if isinstance(value, bool):
        raise TypeError(f"{field} must be numeric, not boolean")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not isfinite(result):
        raise ValueError(f"{field} must be finite")
    if result < 0:
        raise ValueError(f"{field} cannot be negative")
    return result


def normalize_quote(raw: dict[str, Any], source: str, *, now: datetime | None = None,
                    max_age_seconds: int = 180) -> MarketQuote:
    chain = str(raw.get("chain") or "").strip().lower()
    address = str(raw.get("token_address") or raw.get("address") or "").strip()
    if not chain or not address:
        raise ValueError("chain and token_address are required")

    price = _number(raw.get("price_usd"), "price_usd", required=True)
    if price is None or price <= 0:
        raise ValueError("price_usd must be greater than zero")

    observed = raw.get("observed_at")
    if isinstance(observed, str):
        observed = datetime.fromisoformat(observed)
    if observed is None:
        raise ValueError("observed_at is required; undated quotes are not accepted")
    if not isinstance(observed, datetime) or observed.tzinfo is None:
        raise ValueError("observed_at must be a timezone-aware timestamp")

    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    age = (now.astimezone(UTC) - observed.astimezone(UTC)).total_seconds()
    if age < -30:
        raise ValueError("quote timestamp is too far in the future")
    if age > max_age_seconds:
        raise ValueError("quote is stale")

    return MarketQuote(
        chain=chain,
        token_address=address,
        price_usd=price,
        liquidity_usd=_number(raw.get("liquidity_usd"), "liquidity_usd"),
        volume_24h_usd=_number(raw.get("volume_24h_usd"), "volume_24h_usd"),
        market_cap_usd=_number(raw.get("market_cap_usd"), "market_cap_usd"),
        observed_at=observed.astimezone(UTC),
        source=source,
        pool_address=(str(raw["pool_address"]).strip() if raw.get("pool_address") else None),
    )


def collect_quotes(providers: Iterable[MarketDataProvider], chain: str,
                   token_addresses: list[str], *, now: datetime | None = None,
                   max_age_seconds: int = 180) -> ModuleResult:
    quotes: dict[tuple[str, str], MarketQuote] = {}
    warnings: list[str] = []
    errors: list[str] = []
    for provider in providers:
        try:
            for raw in provider.fetch_quotes(chain, token_addresses):
                try:
                    quote = normalize_quote(raw, provider.name, now=now,
                                            max_age_seconds=max_age_seconds)
                    key = (quote.chain, quote.token_address.lower())
                    existing = quotes.get(key)
                    if existing is None or quote.observed_at > existing.observed_at:
                        quotes[key] = quote
                except (TypeError, ValueError) as exc:
                    warnings.append(f"{provider.name}: quote skipped ({exc})")
        except Exception as exc:  # noqa: BLE001 - provider failure isolation is intentional
            errors.append(f"{provider.name}: provider failed ({type(exc).__name__})")

    items = tuple({
        "chain": q.chain, "token_address": q.token_address, "price_usd": q.price_usd,
        "liquidity_usd": q.liquidity_usd, "volume_24h_usd": q.volume_24h_usd,
        "market_cap_usd": q.market_cap_usd, "observed_at": q.observed_at.isoformat(),
        "source": q.source, "pool_address": q.pool_address,
    } for q in quotes.values())
    return ModuleResult(
        module="market_data", contract_version=CONTRACT_VERSION,
        ok=bool(items) or not errors, items=items,
        warnings=tuple(warnings), errors=tuple(errors),
    )


class FixtureMarketProvider:
    def __init__(self, name: str, quotes: Iterable[dict[str, Any]], fail: bool = False):
        self.name, self._quotes, self._fail = name, tuple(quotes), fail

    def fetch_quotes(self, chain: str, token_addresses: list[str]) -> Iterable[dict[str, Any]]:
        if self._fail:
            raise RuntimeError("fixture market provider failure")
        return self._quotes
