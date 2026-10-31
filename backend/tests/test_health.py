from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_stub_returns_501():
    response = client.post("/api/listings/1/purchase")
    assert response.status_code == 501
