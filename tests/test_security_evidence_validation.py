"""Regression tests for strict, fail-closed security evidence validation."""

import math

import pytest

from meme_radar.modules.security import SecurityThresholds, analyze_security


@pytest.mark.parametrize("key", [
    "honeypot", "sell_enabled", "mint_authority_present",
    "freeze_authority_present", "lp_locked",
])
@pytest.mark.parametrize("value", [0, 1, "false", "true"])
def test_boolean_evidence_rejects_non_booleans(key, value):
    with pytest.raises(ValueError):
        analyze_security({key: value})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_percentage_evidence_rejects_non_finite_values(value):
    with pytest.raises(ValueError):
        analyze_security({"top_holder_pct": value})


@pytest.mark.parametrize("value", [-0.01, 100.01])
def test_percentage_evidence_must_be_between_zero_and_one_hundred(value):
    with pytest.raises(ValueError):
        analyze_security({"deployer_pct": value})


@pytest.mark.parametrize("field", [
    "elevated_holder_pct", "elevated_deployer_pct", "high_tax_pct",
])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 101, True])
def test_thresholds_must_be_finite_percentages(field, value):
    values = {
        "elevated_holder_pct": 20.0,
        "elevated_deployer_pct": 10.0,
        "high_tax_pct": 10.0,
    }
    values[field] = value
    with pytest.raises(ValueError):
        analyze_security({}, SecurityThresholds(**values))


def test_missing_evidence_remains_insufficient_not_safe():
    result = analyze_security({"mint_authority_present": False}).items[0]
    assert result["verdict"] == "insufficient_data"
    assert result["evidence_coverage"] == 0.125


def test_confirmed_honeypot_remains_critical():
    result = analyze_security({"honeypot": True}).items[0]
    assert result["verdict"] == "critical_risk"
    assert result["risk_score"] == 100
