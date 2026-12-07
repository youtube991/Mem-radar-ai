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
