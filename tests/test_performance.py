import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from meme_radar.modules.performance import (
    PerformanceStore,
    PriceObservation,
    RecommendationSnapshot,
)


def make_snapshot(**overrides):
    values = {
        "chain": "solana",
        "token_address": "TokenAddress123",
        "symbol": "TEST",
        "recommended_price_usd": 0.000025,
        "price_band_low_usd": 0.000023,
        "price_band_high_usd": 0.000027,
        "price_source": "fixture-feed",
        "score": 82.5,
        "risk_level": "high",
        "analysis_snapshot": {"liquidity_usd": 25000, "holder_concentration_pct": 18},
        "recommended_at": datetime(2026, 12, 1, tzinfo=UTC),
    }
    values.update(overrides)
    return RecommendationSnapshot(**values)


def test_saves_original_recommendation_and_calculates_later_return(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    recommendation_id = store.record_recommendation(snapshot)

    store.record_observation(PriceObservation(
        recommendation_id=recommendation_id,
        price_usd=0.00005,
        price_source="fixture-feed",
        checkpoint="24h",
        observed_at=snapshot.recommended_at + timedelta(hours=24),
    ))

    report = store.report(recommendation_id)
    assert report["recommendation"]["recommended_price_usd"] == 0.000025
    assert report["recommendation"]["price_band_low_usd"] == 0.000023
    assert report["observations"][0]["change_pct"] == pytest.approx(100.0)


def test_original_recommendation_is_not_overwritten_by_observation(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    rec_id = store.record_recommendation(snapshot)
    store.record_observation(PriceObservation(
        recommendation_id=rec_id, price_usd=0.00001, price_source="later-feed"
    ))
    report = store.report(rec_id)
    assert report["recommendation"]["recommended_price_usd"] == 0.000025
    assert report["observations"][0]["price_usd"] == 0.00001


def test_rejects_invalid_price_band():
    with pytest.raises(ValueError):
        make_snapshot(price_band_low_usd=0.000026).validate()


def test_observation_requires_existing_recommendation(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    with pytest.raises(sqlite3.IntegrityError):
        store.record_observation(PriceObservation(
            recommendation_id="missing", price_usd=1.0, price_source="fixture"
        ))


def test_missing_report_returns_none(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    assert store.report("not-found") is None



def test_checkpoint_is_recorded_once_when_elapsed_and_return_is_calculated(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    rec_id = store.record_recommendation(snapshot)
    checkpoint_time = snapshot.recommended_at + timedelta(hours=25)

    first = store.record_due_observation(
        chain="solana",
        token_address="TokenAddress123",
        price_usd=0.00005,
        price_source="fixture-feed",
        observed_at=checkpoint_time,
        liquidity_usd=40000,
        volume_24h_usd=90000,
    )
    second = store.record_due_observation(
        chain="solana",
        token_address="TokenAddress123",
        price_usd=0.00006,
        price_source="fixture-feed",
        observed_at=checkpoint_time + timedelta(minutes=5),
    )

    assert first["recommendation_id"] == rec_id
    assert first["checkpoint"] == "24h"
    assert second is None
    report = store.report(rec_id)
    assert report["observations"][0]["change_pct"] == pytest.approx(100.0)


def test_checkpoint_waits_for_its_time_window(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    store.record_recommendation(snapshot)
    result = store.record_due_observation(
        chain="solana",
        token_address="TokenAddress123",
        price_usd=0.00003,
        price_source="fixture",
        observed_at=snapshot.recommended_at + timedelta(minutes=30),
    )
    assert result is None


def test_performance_list_shows_latest_return(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    rec_id = store.record_recommendation(snapshot)
    store.record_observation(PriceObservation(
        recommendation_id=rec_id,
        price_usd=0.00005,
        price_source="fixture",
        checkpoint="24h",
        observed_at=snapshot.recommended_at + timedelta(hours=24),
    ))
    rows = store.list_performance()
    assert rows[0]["change_pct"] == pytest.approx(100.0)
    assert rows[0]["checkpoint"] == "24h"



def test_summary_calculates_average_median_win_rate_and_worst_drawdown(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    rec_id = store.record_recommendation(snapshot)
    store.record_observation(PriceObservation(
        recommendation_id=rec_id,
        price_usd=0.00005,
        price_source="fixture",
        checkpoint="1h",
        observed_at=snapshot.recommended_at + timedelta(hours=1),
    ))
    store.record_observation(PriceObservation(
        recommendation_id=rec_id,
        price_usd=0.00004,
        price_source="fixture",
        checkpoint="24h",
        observed_at=snapshot.recommended_at + timedelta(hours=24),
    ))
    summary = store.performance_summary()
    assert summary["sample_size"] == 1
    assert summary["win_rate_pct"] == 100
    assert summary["average_change_pct"] == pytest.approx(60.0)
    assert summary["median_change_pct"] == pytest.approx(60.0)
    assert summary["worst_drawdown_pct"] == pytest.approx(-20.0)


def test_lists_due_recommendations_for_background_price_refresh(tmp_path):
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = make_snapshot()
    rec_id = store.record_recommendation(snapshot)
    now = snapshot.recommended_at + timedelta(hours=25)

    due = store.list_due_recommendations(now=now)
    assert len(due) == 1
    assert due[0]["recommendation_id"] == rec_id
    assert due[0]["checkpoint"] == "24h"
    assert due[0]["elapsed_seconds"] == pytest.approx(25 * 3600)

    store.record_due_observation(
        chain="solana",
        token_address="TokenAddress123",
        price_usd=0.00004,
        price_source="dexscreener",
        observed_at=now,
    )
    assert store.list_due_recommendations(now=now) == []


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf"), True])
def test_recommendation_rejects_non_finite_or_boolean_price(invalid):
    with pytest.raises(ValueError, match="finite number"):
        make_snapshot(recommended_price_usd=invalid).validate()


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -1.0, True])
def test_observation_rejects_invalid_market_metrics(invalid):
    observation = PriceObservation(
        recommendation_id="rec",
        price_usd=1.0,
        price_source="fixture",
        liquidity_usd=invalid,
    )
    with pytest.raises(ValueError, match="liquidity_usd"):
        observation.validate()


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf"), True])
def test_observation_rejects_non_finite_or_boolean_price(invalid):
    observation = PriceObservation(
        recommendation_id="rec",
        price_usd=invalid,
        price_source="fixture",
    )
    with pytest.raises(ValueError, match="finite positive"):
        observation.validate()
