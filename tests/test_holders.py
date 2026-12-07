import pytest

from meme_radar.modules.holders import analyze_holders


def test_missing_snapshot_is_unknown_not_decentralized():
    item = analyze_holders({}).items[0]
    assert item["verdict"] == "insufficient_data"
    assert item["risk_score"] is None


def test_concentrated_top_holders_and_deployer_are_flagged():
    item = analyze_holders({
        "top_1_pct": 28,
        "top_5_pct": 64,
        "deployer_pct": 15,
        "known_insider_pct": 12,
        "holder_count": 30,
    }).items[0]
    assert item["verdict"] == "high_concentration"
    assert item["risk_score"] >= 50


def test_balanced_distribution_has_no_major_flag():
    item = analyze_holders({
        "top_1_pct": 2,
        "top_5_pct": 12,
        "deployer_pct": 1,
        "known_insider_pct": 0,
        "holder_count": 1000,
    }).items[0]
    assert item["verdict"] == "no_major_concentration_flag"


@pytest.mark.parametrize("value", [-1, 101])
def test_invalid_percentages_are_rejected(value):
    with pytest.raises(ValueError):
        analyze_holders({"top_1_pct": value})


def test_missing_fields_reduce_evidence_coverage():
    item = analyze_holders({"top_1_pct": 5, "top_5_pct": 20}).items[0]
    assert item["evidence_coverage"] == 0.4
    assert item["verdict"] == "insufficient_data"
