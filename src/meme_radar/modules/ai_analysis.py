"""Evidence-constrained AI explanation adapter; model client is injected by the backend."""

from collections.abc import Callable
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult

ALLOWED_EVIDENCE = {
    "chain", "address", "symbol", "name", "price_usd", "liquidity_usd",
    "volume_24h_usd", "buys_1h", "sells_1h", "age_minutes",
    "security_risk_score", "security_verdict", "sell_tax_pct", "security_findings",
    "security_evidence_coverage", "critical_security_passed",
    "missing_critical_checks", "failed_critical_checks", "lp_lock_evidence_passed", "lp_lock_evidence_scope",
    "holder_risk_score", "holder_verdict", "holder_findings",
    "organic_score", "is_verified", "quote_age_seconds", "source",
    "market_data_source", "market_data_observed_at",
    "token_program", "token_2022_extensions_present",
    "token_2022_extensions_reviewed", "token_2022_extension_report",
    "sell_simulation_success", "jupiter_sell_route_available",
    "jupiter_sell_simulation_status", "rugcheck_score_normalized",
    "rugcheck_lp_locked_pct", "goplus_is_in_dex",
    "goplus_lp_locked_pct_reported", "goplus_lp_unlocked_pct_reported",
    "goplus_lp_lock_scope", "goplus_non_transferable",
    "goplus_default_account_state",
}


def _sanitize_evidence_value(value: Any, *, depth: int = 0) -> Any:
    """Bound untrusted provider values before they enter an external model prompt."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if isfinite(value) else None
    if isinstance(value, str):
        return value[:500]
    if depth >= 3:
        return None
    if isinstance(value, (list, tuple)):
        return [
            _sanitize_evidence_value(item, depth=depth + 1)
            for item in value[:20]
        ]
    if isinstance(value, dict):
        return {
            str(key)[:80]: _sanitize_evidence_value(item, depth=depth + 1)
            for key, item in list(value.items())[:20]
            if isinstance(key, str)
        }
    return None


def analyze_candidate(
    evidence: dict[str, Any],
    model_client: Callable[[dict[str, Any]], dict[str, Any]],
) -> ModuleResult:
    """Ask an injected model to explain supplied evidence; never invent missing metrics."""
    if not callable(model_client):
        raise TypeError("model_client must be callable")
    if not isinstance(evidence, dict):
        raise TypeError("evidence must be an object")
    safe_evidence = {
        key: _sanitize_evidence_value(value)
        for key, value in evidence.items()
        if key in ALLOWED_EVIDENCE
    }
    required = ("chain", "address")
    if any(
        not isinstance(safe_evidence.get(key), str)
        or not safe_evidence[key]
        or len(safe_evidence[key]) > 128
        for key in required
    ):
        return ModuleResult(
            module="ai_analysis",
            contract_version=CONTRACT_VERSION,
            ok=False,
            errors=("chain and token address are required for analysis",),
        )
    request = {
        "task": "Explain this meme-token research snapshot. Do not predict returns or recommend a trade.",
        "rules": [
            "Use only facts in evidence.",
            "If a metric is absent, say it is unavailable; never infer it.",
            "Separate positive signals, risks, and unknowns.",
            "Do not claim a token is safe or guaranteed to rise.",
            "Return JSON with summary, positive_signals, risks, unknowns, confidence.",
        ],
        "evidence": safe_evidence,
    }
    response = model_client(request)
    if not isinstance(response, dict):
        raise TypeError("AI provider must return a JSON object")
    summary = response.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 1200:
        raise ValueError("AI summary must be a non-empty string up to 1200 characters")
    lists = {}
    for key in ("positive_signals", "risks", "unknowns"):
        value = response.get(key, [])
        if not isinstance(value, list) or len(value) > 12 or not all(isinstance(item, str) and len(item) <= 240 for item in value):
            raise ValueError(f"{key} must be a list of up to 12 short strings")
        lists[key] = tuple(value)
    confidence = response.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1")
    return ModuleResult(
        module="ai_analysis",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=({
            "chain": safe_evidence["chain"],
            "address": safe_evidence["address"],
            "summary": summary.strip(),
            **lists,
            "confidence": float(confidence),
            "evidence_keys_used": tuple(sorted(safe_evidence)),
            "disclaimer": "AI-generated explanation of supplied evidence, not a prediction, audit, or trade instruction.",
        },),
    )
