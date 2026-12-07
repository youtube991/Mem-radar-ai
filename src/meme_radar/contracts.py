"""Stable, provider-neutral contracts shared by independent modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class TokenCandidate:
    chain: str
    address: str
    symbol: str | None = None
    name: str | None = None
    source: str | None = None
    first_seen_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Evidence:
    key: str
    value: Any
    source: str
    observed_at: datetime
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class ModuleResult:
    module: str
    contract_version: str
    ok: bool
    items: tuple[dict[str, Any], ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


CONTRACT_VERSION = "1.0"
