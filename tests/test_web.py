from fastapi.testclient import TestClient

from meme_radar import web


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
