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
