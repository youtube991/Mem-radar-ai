"""Provider-neutral discovery core. No network calls or trading actions live here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Protocol

from meme_radar.contracts import ModuleResult, TokenCandidate, CONTRACT_VERSION


class DiscoveryProvider(Protocol):
    """Adapter contract implemented separately by each launchpad/data provider."""

    name: str

    def fetch_new_tokens(self) -> Iterable[dict[str, Any]]:
        """Return raw provider records. Implementations must enforce timeouts."""


@dataclass(frozen=True, slots=True)
class DiscoveryConfig:
    allowed_chains: frozenset[str] = frozenset({"solana", "ethereum", "base", "bsc"})
    max_records_per_provider: int = 500


def normalize_record(raw: dict[str, Any], provider: str) -> TokenCandidate:
    """Normalize a raw record; reject records without chain/address identity."""
    chain = str(raw.get("chain") or "").strip().lower()
    address = str(raw.get("address") or raw.get("token_address") or "").strip()
    if not chain or not address:
        raise ValueError("record requires non-empty chain and address")
    first_seen = raw.get("first_seen_at")
    if isinstance(first_seen, str):
        first_seen = datetime.fromisoformat(first_seen.replace("Z", "+00:00"))
    if first_seen is not None and not isinstance(first_seen, datetime):
        raise ValueError("first_seen_at must be an ISO timestamp or datetime")
    return TokenCandidate(
        chain=chain,
        address=address,
        symbol=_optional_text(raw.get("symbol")),
        name=_optional_text(raw.get("name")),
        source=provider,
        first_seen_at=first_seen,
        metadata={"provider_record": dict(raw)},
    )


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def discover(providers: Iterable[DiscoveryProvider], config: DiscoveryConfig | None = None) -> ModuleResult:
    """Collect, validate and deduplicate candidates without ranking them."""
    config = config or DiscoveryConfig()
    candidates: dict[tuple[str, str], TokenCandidate] = {}
    warnings: list[str] = []
    errors: list[str] = []

    for provider in providers:
        try:
            records = provider.fetch_new_tokens()
            for index, raw in enumerate(records):
                if index >= config.max_records_per_provider:
                    warnings.append(f"{provider.name}: record limit reached")
                    break
                try:
                    candidate = normalize_record(raw, provider.name)
                    if candidate.chain not in config.allowed_chains:
                        warnings.append(f"{provider.name}: unsupported chain '{candidate.chain}' skipped")
                        continue
                    key = (candidate.chain, candidate.address.lower())
                    if key not in candidates:
                        candidates[key] = candidate
                except (TypeError, ValueError) as exc:
                    warnings.append(f"{provider.name}: invalid record skipped ({exc})")
        except Exception as exc:  # isolate a provider failure from healthy providers
            errors.append(f"{provider.name}: provider failed ({type(exc).__name__})")

    return ModuleResult(
        module="discovery",
        contract_version=CONTRACT_VERSION,
        ok=bool(candidates) or not errors,
        items=tuple({
            "chain": item.chain,
            "address": item.address,
            "symbol": item.symbol,
            "name": item.name,
            "source": item.source,
            "first_seen_at": item.first_seen_at.isoformat() if item.first_seen_at else None,
        } for item in candidates.values()),
        warnings=tuple(warnings),
        errors=tuple(errors),
    )


class FixtureProvider:
    """Deterministic provider for isolated tests and local development."""

    def __init__(self, name: str, records: Iterable[dict[str, Any]], fail: bool = False):
        self.name = name
        self._records = tuple(records)
        self._fail = fail

    def fetch_new_tokens(self) -> Iterable[dict[str, Any]]:
        if self._fail:
            raise RuntimeError("fixture provider failure")
        return self._records
