# isort: skip_file
import pytest

from meme_radar.modules.performance import RecommendationSnapshot
from meme_radar.modules.performance_postgres import (
    PostgresPerformanceStore,
    _PostgresConnection,
)


class FakeConnection:
    def __init__(self):
        self.query = None
        self.params = None

    def execute(self, query, params=()):
        self.query = query
        self.params = params
        return "cursor"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_postgres_connection_adapter_translates_qmark_parameters():
    raw = FakeConnection()
    adapter = _PostgresConnection(raw)
    assert adapter.execute("SELECT * FROM tokens WHERE chain = ? AND address = ?", ("solana", "mint")) == "cursor"
    assert raw.query == "SELECT * FROM tokens WHERE chain = %s AND address = %s"
    assert raw.params == ("solana", "mint")


def test_postgres_store_rejects_non_postgres_url():
    with pytest.raises(ValueError, match="PostgreSQL"):
        PostgresPerformanceStore("sqlite:///not-postgres.db")


def test_postgres_store_round_trips_recommendations_and_checkpoints():
    import os
    from datetime import UTC, datetime, timedelta

    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is only configured in the Postgres CI job")

    store = PostgresPerformanceStore(database_url)
    recommended_at = datetime.now(UTC) - timedelta(hours=25)
    snapshot = RecommendationSnapshot(
        chain="solana",
        token_address="PostgresIntegrationToken",
        symbol="PGTEST",
        recommended_price_usd=0.01,
        price_band_low_usd=0.009,
        price_band_high_usd=0.011,
        price_source="fixture",
        recommended_at=recommended_at,
        analysis_snapshot={"critical_security_passed": True},
    )
    recommendation_id = store.record_recommendation(snapshot)
    due = store.list_due_recommendations(now=datetime.now(UTC))
    matching = [item for item in due if item["recommendation_id"] == recommendation_id]
    assert matching and matching[0]["checkpoint"] == "24h"

    observed_at = datetime.now(UTC)
    recorded = store.record_due_observation(
        chain="solana",
        token_address="PostgresIntegrationToken",
        price_usd=0.012,
        price_source="dexscreener",
        observed_at=observed_at,
        liquidity_usd=50000,
        volume_24h_usd=90000,
    )
    assert recorded and recorded["checkpoint"] == "24h"
    report = store.report(recommendation_id)
    assert report["observations"][0]["price_source"] == "dexscreener"
    assert report["observations"][0]["change_pct"] == pytest.approx(20.0)
