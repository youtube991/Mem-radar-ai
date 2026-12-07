"""Evidence-constrained AI explanation adapter; model client is injected by the backend."""

from collections.abc import Callable
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult


ALLOWED_EVIDENCE = {
    "chain", "address", "symbol", "name", "price_usd", "liquidity_usd",
    "volume_24h_usd", "buys_1h", "sells_1h", "age_minutes",
    "security_risk_score", "security_verdict", "security_findings",
    "holder_risk_score", "holder_verdict", "holder_findings",
    "organic_score", "is_verified", "quote_age_seconds", "source",
}


def analyze_candidate(
    evidence: dict[str, Any],
    model_client: Callable[[dict[str, Any]], dict[str, Any]],
) -> ModuleResult:
    """Ask an injected model to explain supplied evidence; never invent missing metrics."""
    if not callable(model_client):
        raise TypeError("model_client must be callable")
    safe_evidence = {key: value for key, value in evidence.items() if key in ALLOWED_EVIDENCE}
    required = ("chain", "address")
    if any(not safe_evidence.get(key) for key in required):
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
        raise ValueError("AI provider must return a JSON object")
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
