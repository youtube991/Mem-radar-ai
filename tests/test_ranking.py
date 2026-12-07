import pytest

from meme_radar.modules.ranking import rank_candidates, score_candidate


def candidate(**overrides):
    value = {
        "chain": "solana",
        "address": "token-1",
        "price_usd": 0.0001,
        "liquidity_usd": 30000,
        "volume_24h_usd": 50000,
        "buys_1h": 800,
        "sells_1h": 200,
        "age_minutes": 60,
        "security_risk_score": 10,
        "security_verdict": "no_major_flag_detected",
        "critical_security_passed": True,
        "quote_age_seconds": 20,
    }
    return {**value, **overrides}


def test_high_quality_candidate_is_scored_and_explained():
    result = score_candidate(candidate())
    assert result["eligible"] is True
    assert result["score"] >= 55
    assert set(result["components"]) == {
        "liquidity", "volume_momentum", "buy_pressure",
        "early_stage", "security", "data_freshness",
    }


def test_missing_data_is_not_scored():
    result = score_candidate({"chain": "solana", "address": "x"})
    assert result["status"] == "insufficient_data"
    assert result["eligible"] is False


def test_stale_or_low_liquidity_candidate_is_excluded():
    result = score_candidate(candidate(liquidity_usd=1000, quote_age_seconds=900))
    assert result["status"] == "excluded"
    assert "liquidity_below_5000_usd" in result["exclusions"]
    assert "market_quote_older_than_5_minutes" in result["exclusions"]


def test_critical_security_result_is_excluded():
    result = score_candidate(candidate(security_verdict="critical_risk"))
    assert result["eligible"] is False
    assert result["status"] == "excluded"


def test_ranker_returns_fewer_than_limit_when_not_enough_candidates():
    result = rank_candidates([candidate(), candidate(address="token-2", security_risk_score=90)], limit=5)
    assert len(result.items) == 1


def test_invalid_values_are_rejected():
    with pytest.raises(ValueError):
        score_candidate(candidate(price_usd=0))


def test_candidate_without_critical_sellability_or_lp_checks_is_excluded():
    result = score_candidate(candidate(critical_security_passed=False))
    assert result["eligible"] is False
    assert "critical_sellability_or_liquidity_check_not_passed" in result["exclusions"]


def test_missing_critical_security_field_is_insufficient_data():
    value = candidate()
    value.pop("critical_security_passed")
    result = score_candidate(value)
    assert result["status"] == "insufficient_data"
    assert result["eligible"] is False


def test_insufficient_security_evidence_is_excluded():
    result = score_candidate(candidate(security_verdict="insufficient_data"))
    assert result["eligible"] is False
    assert result["status"] == "excluded"
    assert "security_verdict_blocks_candidate" in result["exclusions"]


def test_candidate_with_extreme_sell_tax_is_excluded_even_if_simulation_passes():
    candidate = {
        "chain": "base",
        "address": "0x" + "a" * 40,
        "price_usd": 0.01,
        "liquidity_usd": 100000,
        "volume_24h_usd": 200000,
        "buys_1h": 90,
        "sells_1h": 10,
        "age_minutes": 10,
        "security_risk_score": 15,
        "quote_age_seconds": 10,
        "critical_security_passed": True,
        "security_verdict": "elevated_risk",
        "sell_tax_pct": 99,
    }
    scored = score_candidate(candidate)
    assert scored["eligible"] is False
    assert "sell_tax_above_10_percent" in scored["exclusions"]
