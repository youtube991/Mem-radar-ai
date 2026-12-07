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
