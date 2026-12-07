from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from meme_radar import web
from meme_radar.contracts import CONTRACT_VERSION, ModuleResult
from meme_radar.modules.performance import PerformanceStore, RecommendationSnapshot


def test_health_is_read_only():
    client = TestClient(web.app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["trading_enabled"] is False


def test_dashboard_serves_mobile_ui():
    client = TestClient(web.app)
    response = client.get("/")
    assert response.status_code == 200
    assert "Meme Radar AI" in response.text
    assert "Piyasayı Tara" in response.text


def test_dashboard_password_protects_ui_and_scan(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-only-password")
    client = TestClient(web.app)
    assert client.get("/").status_code == 401
    assert client.get("/api/scan").status_code == 401
    assert client.get("/", auth=("admin", "test-only-password")).status_code == 200



def test_scan_records_recommendation_history_and_csv_backup(monkeypatch, tmp_path):
    monkeypatch.setenv("PERFORMANCE_DB_PATH", str(tmp_path / "history.sqlite3"))
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.setattr(web, "scan_once", lambda: {
        "scanned_at": "2026-12-07T12:00:00+00:00",
        "providers": {},
        "discovered_count": 1,
        "qualified_count": 1,
        "watchlist": [],
        "top_candidates": [{
            "chain": "solana",
            "address": "TokenAddress123",
            "symbol": "TEST",
            "price_usd": 0.00125,
            "sources": ["jupiter"],
            "market_data_source": "jupiter",
            "market_data_observed_at": "2026-12-07T12:00:00+00:00",
            "quote_age_seconds": 0,
            "score": 81.5,
            "security_verdict": "low_risk_evidence",
            "liquidity_usd": 50000,
        }],
        "warnings": [],
        "execution_mode": "read_only",
        "trading_enabled": False,
    })
    client = TestClient(web.app)
    scan_response = client.get("/api/scan")
    assert scan_response.status_code == 200

    history = client.get("/api/recommendations")
    assert history.status_code == 200
    body = history.json()
    assert body["count"] == 1
    assert body["items"][0]["token_address"] == "TokenAddress123"
    assert body["items"][0]["recommended_price_usd"] == 0.00125

    backup = client.get("/api/recommendations/export.csv")
    assert backup.status_code == 200
    assert "TokenAddress123" in backup.text
    assert "recommendation_id" in backup.text

    performance_backup = client.get("/api/performance/export.csv")
    assert performance_backup.status_code == 200
    assert "elapsed_seconds" in performance_backup.text
    assert "checkpoint" in performance_backup.text


def test_recommendation_endpoints_require_password(monkeypatch, tmp_path):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-only-password")
    monkeypatch.setenv("PERFORMANCE_DB_PATH", str(tmp_path / "history.sqlite3"))
    client = TestClient(web.app)
    assert client.get("/api/recommendations").status_code == 401
    assert client.get("/api/recommendations/export.csv").status_code == 401



def test_performance_api_reports_price_only_results(monkeypatch, tmp_path):
    from datetime import UTC, datetime, timedelta

    from meme_radar.modules.performance import (
        PerformanceStore,
        PriceObservation,
        RecommendationSnapshot,
    )

    monkeypatch.setenv("PERFORMANCE_DB_PATH", str(tmp_path / "history.sqlite3"))
    store = PerformanceStore(tmp_path / "history.sqlite3")
    snapshot = RecommendationSnapshot(
        chain="solana",
        token_address="TokenAddress123",
        symbol="TEST",
        recommended_price_usd=0.001,
        price_band_low_usd=0.001,
        price_band_high_usd=0.001,
        price_source="fixture",
        recommended_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    rec_id = store.record_recommendation(snapshot)
    store.record_observation(PriceObservation(
        recommendation_id=rec_id,
        price_usd=0.002,
        price_source="fixture",
        checkpoint="24h",
        observed_at=snapshot.recommended_at + timedelta(hours=24),
    ))
    response = TestClient(web.app).get("/api/performance")
    assert response.status_code == 200
    payload = response.json()
    assert payload["observed_count"] == 1
    assert payload["win_rate_pct"] == 100
    assert payload["items"][0]["change_pct"] == 100
    assert payload["returns_are_price_only"] is True



def test_optional_pumpfun_collector_starts_and_stops_with_web_app(monkeypatch):
    from threading import Event

    from meme_radar.workers import pumpfun_stream_worker

    started = Event()

    async def fake_collector(stop_event):
        started.set()
        await stop_event.wait()

    monkeypatch.setenv("PUMPFUN_STREAM_ENABLED", "true")
    monkeypatch.setattr(pumpfun_stream_worker, "run_collector", fake_collector)
    with TestClient(web.app) as client:
        assert client.get("/api/health").json()["pumpfun_stream_enabled"] is True
        assert started.wait(timeout=2)


def test_health_reports_configured_capabilities_without_exposing_secrets(monkeypatch):
    monkeypatch.setenv("GOPLUS_ACCESS_TOKEN", "test-secret")
    monkeypatch.setenv("AI_API_KEY", "test-secret")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-secret")
    payload = TestClient(web.app).get("/api/health").json()
    assert payload["capabilities"]["goplus_configured"] is True
    assert payload["capabilities"]["ai_configured"] is True
    assert payload["capabilities"]["dashboard_auth_configured"] is True
    assert "test-secret" not in str(payload)


def test_performance_store_uses_postgres_when_database_url_is_set(monkeypatch):
    class FakePostgresStore:
        def __init__(self, database_url):
            self.database_url = database_url

    monkeypatch.setattr(web, "PostgresPerformanceStore", FakePostgresStore)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@example.test/db")
    store = web._performance_store()
    assert store.database_url == "postgresql://user:pass@example.test/db"


def test_due_performance_checkpoint_refreshes_token_outside_watchlist(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PERFORMANCE_DB_PATH", str(tmp_path / "performance.sqlite"))
    store = PerformanceStore(tmp_path / "performance.sqlite")
    snapshot = RecommendationSnapshot(
        chain="solana",
        token_address="OldTokenAddress",
        symbol="OLD",
        recommended_price_usd=0.01,
        price_band_low_usd=0.009,
        price_band_high_usd=0.011,
        price_source="initial-feed",
        recommended_at=datetime.now(UTC) - timedelta(hours=25),
    )
    recommendation_id = store.record_recommendation(snapshot)
    called = []

    def fake_quote(chain, address):
        called.append((chain, address))
        return ModuleResult(
            module="test_quote",
            contract_version=CONTRACT_VERSION,
            ok=True,
            items=({
                "price_usd": 0.02,
                "observed_at": datetime.now(UTC).isoformat(),
                "liquidity_usd": 50000,
                "volume_24h_usd": 80000,
                "market_cap_usd": 250000,
            },),
        )

    monkeypatch.setattr(web, "fetch_token_quote", fake_quote)
    web._record_scan_recommendations({"top_candidates": [], "watchlist": []})

    report = store.report(recommendation_id)
    assert called == [("solana", "OldTokenAddress")]
    assert report["observations"][0]["checkpoint"] == "24h"
    assert report["observations"][0]["price_source"] == "dexscreener"
    assert report["observations"][0]["change_pct"] == pytest.approx(100.0)


def test_production_refuses_public_access_without_dashboard_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    client = TestClient(web.app)
    assert client.get("/").status_code == 503
    assert client.get("/api/health").status_code == 200


def test_stale_historical_quote_is_not_recorded_as_checkpoint(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PERFORMANCE_DB_PATH", str(tmp_path / "stale-performance.sqlite"))
    store = PerformanceStore(tmp_path / "stale-performance.sqlite")
    recommendation_id = store.record_recommendation(RecommendationSnapshot(
        chain="solana",
        token_address="OldStaleToken",
        symbol="STALE",
        recommended_price_usd=0.01,
        price_band_low_usd=0.009,
        price_band_high_usd=0.011,
        price_source="initial-feed",
        recommended_at=datetime.now(UTC) - timedelta(hours=25),
    ))

    def stale_quote(chain, address):
        return ModuleResult(
            module="test_quote",
            contract_version=CONTRACT_VERSION,
            ok=True,
            items=({
                "price_usd": 0.02,
                "observed_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(),
            },),
        )

    monkeypatch.setattr(web, "fetch_token_quote", stale_quote)
    web._record_scan_recommendations({"top_candidates": [], "watchlist": []})
    assert store.report(recommendation_id)["observations"] == []


def test_production_requires_durable_database_after_authentication(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "a-strong-test-password-123")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    client = TestClient(web.app)
    response = client.get("/", auth=("admin", "a-strong-test-password-123"))
    assert response.status_code == 503
    assert "DATABASE_URL" in response.text


def test_production_rejects_short_dashboard_password(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "too-short")
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused:unused@example.invalid/db")
    client = TestClient(web.app)
    response = client.get("/", auth=("admin", "too-short"))
    assert response.status_code == 503
    assert "16 characters" in response.text


def test_health_reports_production_not_ready_without_password_and_database(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = TestClient(web.app).get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["status"] == "degraded"
    assert body["capabilities"]["database_configured"] is False
    assert len(body["readiness_warnings"]) == 2
