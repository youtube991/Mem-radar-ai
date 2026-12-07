import pytest

from meme_radar.modules.ai_analysis import analyze_candidate


def test_ai_request_contains_only_allowlisted_evidence_and_returns_explanation():
    seen = {}
    def model(request):
        seen.update(request)
        return {
            "summary": "Liquidity and volume are present in this snapshot.",
            "positive_signals": ["Liquidity value is available."],
            "risks": [],
            "unknowns": ["Holder distribution is unavailable."],
            "confidence": 0.72,
        }
    result = analyze_candidate({
        "chain": "solana",
        "address": "mint1",
        "liquidity_usd": 10000,
        "private_key": "must-never-be-forwarded",
    }, model)
    assert result.ok
    assert "private_key" not in seen["evidence"]
    assert result.items[0]["confidence"] == 0.72


def test_missing_identity_fails_closed_without_model_call():
    called = False
    def model(_):
        nonlocal called
        called = True
        return {}
    result = analyze_candidate({"symbol": "DOG"}, model)
    assert not result.ok
    assert called is False


def test_invalid_model_output_is_rejected():
    with pytest.raises(ValueError):
        analyze_candidate({"chain": "solana", "address": "mint1"}, lambda _: {"summary": ""})


def test_model_confidence_must_be_bounded():
    response = {
        "summary": "Snapshot summary",
        "positive_signals": [],
        "risks": [],
        "unknowns": [],
        "confidence": 4,
    }
    with pytest.raises(ValueError):
        analyze_candidate({"chain": "solana", "address": "mint1"}, lambda _: response)


def test_ai_receives_security_gate_and_token2022_evidence_but_not_holder_wallet():
    seen = {}

    def model(request):
        seen.update(request)
        return {
            "summary": "Token-2022 uzantı durumu ve satış simülasyonu incelendi.",
            "positive_signals": [],
            "risks": ["Kritik güvenlik kanıtları eksik."],
            "unknowns": ["İkincil likidite havuzları doğrulanmadı."],
            "confidence": 0.5,
        }

    result = analyze_candidate({
        "chain": "solana",
        "address": "mint1",
        "critical_security_passed": False,
        "missing_critical_checks": ["lp_locked"],
        "token_2022_extensions_reviewed": False,
        "jupiter_sell_simulation_status": "inconclusive",
        "jupiter_sell_simulation_taker": "public-holder-address",
    }, model)
    assert result.ok
    assert seen["evidence"]["token_2022_extensions_reviewed"] is False
    assert seen["evidence"]["jupiter_sell_simulation_status"] == "inconclusive"
    assert "jupiter_sell_simulation_taker" not in seen["evidence"]


def test_ai_evidence_is_bounded_and_non_json_values_are_discarded():
    seen = {}

    def model(request):
        seen.update(request)
        return {
            "summary": "Bounded evidence snapshot.",
            "positive_signals": [],
            "risks": [],
            "unknowns": [],
            "confidence": 0.5,
        }

    result = analyze_candidate({
        "chain": "solana",
        "address": "mint1",
        "name": "N" * 1000,
        "security_findings": ["F" * 1000] * 50,
        "unapproved_secret": "must-not-leak",
        "token_2022_extension_report": {"opaque": object()},
    }, model)
    assert result.ok
    assert len(seen["evidence"]["name"]) == 500
    assert len(seen["evidence"]["security_findings"]) == 20
    assert len(seen["evidence"]["security_findings"][0]) == 500
    assert "unapproved_secret" not in seen["evidence"]
    assert seen["evidence"]["token_2022_extension_report"]["opaque"] is None


def test_ai_rejects_non_string_or_oversized_token_identity():
    called = False

    def model(_):
        nonlocal called
        called = True
        return {}

    result = analyze_candidate({"chain": "solana", "address": ["bad"]}, model)
    assert not result.ok
    assert called is False
