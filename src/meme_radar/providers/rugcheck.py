"""Read-only RugCheck summary adapter for Solana token risk context.

RugCheck's LP percentage is third-party reported evidence. It is deliberately
not promoted to a verified on-chain LP-lock boolean by this adapter.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.providers.http import get_json

BASE_URL = "https://api.rugcheck.xyz/v1/tokens"


def _valid_mint(value: str) -> bool:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    return (
        isinstance(value, str)
        and 32 <= len(value) <= 44
        and all(char in alphabet for char in value)
    )


def _bounded_number(value: Any, key: str, maximum: float = 100.0) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{key} must be numeric")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be numeric") from exc
    if not isfinite(parsed) or parsed < 0 or parsed > maximum:
        raise ValueError(f"{key} must be finite and between 0 and {maximum}")
    return parsed


def fetch_rugcheck_summary(
    mint: str,
    transport: Callable[..., object] = get_json,
) -> ModuleResult:
    """Fetch cached/public summary; preserve LP lock as provider-reported only."""
    if not _valid_mint(mint):
        raise ValueError("mint must be a valid-looking Solana base58 address")
    payload = transport(f"{BASE_URL}/{mint}/report/summary")
    if not isinstance(payload, dict):
        raise TypeError("unexpected RugCheck response")
    if payload.get("error"):
        raise RuntimeError("RugCheck returned an error report")

    lp_locked_pct = _bounded_number(payload.get("lpLockedPct"), "lpLockedPct")
    normalized_score = _bounded_number(
        payload.get("score_normalised"), "score_normalised"
    )
    raw_score = payload.get("score")
    if raw_score is not None and (
        isinstance(raw_score, bool) or not isinstance(raw_score, int) or raw_score < 0
    ):
        raise ValueError("RugCheck score must be a non-negative integer")
    risks = payload.get("risks", [])
    if not isinstance(risks, list):
        raise ValueError("RugCheck risks must be a list")
    safe_risks = []
    for risk in risks[:100]:
        if not isinstance(risk, dict):
            continue
        safe_risks.append({
            "name": str(risk.get("name") or "")[:120],
            "level": str(risk.get("level") or "")[:40],
            "description": str(risk.get("description") or "")[:500],
            "value": str(risk.get("value") or "")[:120],
        })

    retrieved_at = datetime.now(UTC).isoformat()
    return ModuleResult(
        module="provider_rugcheck_summary",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "chain": "solana",
            "address": mint,
            "rugcheck_score_normalized": normalized_score,
            "rugcheck_score_raw": raw_score,
            "rugcheck_lp_locked_pct": lp_locked_pct,
            "rugcheck_token_program": payload.get("tokenProgram"),
            "rugcheck_risks": safe_risks,
            "rugcheck_retrieved_at": retrieved_at,
            "security_evidence": {
                # Summary percentages are not sufficient proof of the specific
                # pool's locker owner, lock expiry, or redeem authority.
                "lp_locked": None,
            },
            "security_evidence_sources": {
                "rugcheck_summary": {
                    "provider": "rugcheck.xyz",
                    "retrieved_at": retrieved_at,
                    "endpoint": "token report summary",
                },
            },
        },),
        warnings=(
            "RugCheck LP lock percentage is provider-reported context, not independent on-chain lock verification.",
        ) if lp_locked_pct is not None else (
            "RugCheck did not provide an LP lock percentage; LP lock remains unknown.",
        ),
    )
