"""Transparent candidate scoring and ranking; informational only."""

from collections.abc import Iterable
from math import isfinite
from typing import Any

from meme_radar.contracts import CONTRACT_VERSION, ModuleResult

REQUIRED = (
    "chain", "address", "price_usd", "liquidity_usd", "volume_24h_usd",
    "buys_1h", "sells_1h", "age_minutes", "security_risk_score", "quote_age_seconds",
    "critical_security_passed",
)


def _finite_number(value: Any, key: str) -> float:
    if isinstance(value, bool):
        raise TypeError(f"{key} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{key} must be numeric") from exc
    if number < 0 or not isfinite(number):
        raise ValueError(f"{key} must be finite and non-negative")
    return number


def score_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Score one candidate using fixed, explainable factors and strict data gates."""
    missing = [key for key in REQUIRED if candidate.get(key) is None]
    if missing:
        return {"eligible": False, "status": "insufficient_data", "missing_fields": tuple(missing)}

    liquidity = _finite_number(candidate["liquidity_usd"], "liquidity_usd")
    volume = _finite_number(candidate["volume_24h_usd"], "volume_24h_usd")
    buys = _finite_number(candidate["buys_1h"], "buys_1h")
    sells = _finite_number(candidate["sells_1h"], "sells_1h")
    age = _finite_number(candidate["age_minutes"], "age_minutes")
    risk = _finite_number(candidate["security_risk_score"], "security_risk_score")
    quote_age = _finite_number(candidate["quote_age_seconds"], "quote_age_seconds")
    price = _finite_number(candidate["price_usd"], "price_usd")

    if not candidate["chain"] or not candidate["address"]:
        raise ValueError("chain and address must be non-empty")
    if price <= 0:
        raise ValueError("price_usd must be greater than zero")
    if risk > 100:
        raise ValueError("security_risk_score cannot exceed 100")

    exclusions = []
    if liquidity < 5_000:
        exclusions.append("liquidity_below_5000_usd")
    if quote_age > 300:
        exclusions.append("market_quote_older_than_5_minutes")
    if risk >= 70:
        exclusions.append("security_risk_score_at_least_70")
    sell_tax = candidate.get("sell_tax_pct")
    if sell_tax is not None and _finite_number(sell_tax, "sell_tax_pct") > 10:
        exclusions.append("sell_tax_above_10_percent")
    if candidate["critical_security_passed"] is not True:
        exclusions.append("critical_sellability_or_liquidity_check_not_passed")
    if candidate.get("security_verdict") in {"critical_risk", "high_risk", "insufficient_data"}:
        exclusions.append("security_verdict_blocks_candidate")

    if exclusions:
        return {
            "eligible": False,
            "status": "excluded",
            "exclusions": tuple(exclusions),
            "score": None,
        }

    liquidity_score = min(100.0, liquidity / 25_000 * 100)
    volume_ratio = volume / liquidity if liquidity else 0.0
    volume_score = min(100.0, volume_ratio / 2 * 100)
    trade_total = buys + sells
    buy_pressure = buys / trade_total if trade_total else 0.0
    buy_score = max(0.0, min(100.0, (buy_pressure - 0.4) / 0.3 * 100))
    age_score = max(0.0, 100.0 - max(0.0, age - 30.0) / 1410.0 * 100)
    security_score = 100.0 - risk
    freshness_score = max(0.0, 100.0 - quote_age / 300.0 * 100)

    components = {
        "liquidity": round(liquidity_score, 2),
        "volume_momentum": round(volume_score, 2),
        "buy_pressure": round(buy_score, 2),
        "early_stage": round(age_score, 2),
        "security": round(security_score, 2),
        "data_freshness": round(freshness_score, 2),
    }
    score = (
        liquidity_score * 0.20
        + volume_score * 0.20
        + buy_score * 0.15
        + age_score * 0.10
        + security_score * 0.25
        + freshness_score * 0.10
    )
    return {
        "eligible": score >= 55,
        "status": "ranked" if score >= 55 else "below_score_threshold",
        "score": round(score, 2),
        "components": components,
        "metrics": {
            "volume_to_liquidity": round(volume_ratio, 4),
            "buy_pressure": round(buy_pressure, 4),
            "quote_age_seconds": quote_age,
        },
    }


def rank_candidates(candidates: Iterable[dict[str, Any]], limit: int = 5) -> ModuleResult:
    """Return up to limit eligible candidates; never pad the list with weak tokens."""
    if isinstance(limit, bool) or limit < 1 or limit > 20:
        raise ValueError("limit must be between 1 and 20")
    ranked = []
    warnings = []
    for candidate in candidates:
        try:
            scored = score_candidate(candidate)
        except (TypeError, ValueError) as exc:
            warnings.append(f"invalid candidate skipped: {exc}")
            continue
        if scored["eligible"]:
            ranked.append({**candidate, **scored})
        else:
            warnings.append(f"{candidate.get('chain', 'unknown')}:{candidate.get('address', 'unknown')} - {scored['status']}")
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ModuleResult(
        module="ranking",
        contract_version=CONTRACT_VERSION,
        ok=True,
        items=tuple(ranked[:limit]),
        warnings=tuple(warnings),
    )
