from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_marketplace_requires_authentication():
    response = client.post("/api/listings/1/purchase", json={"expected_price": 1})
    assert response.status_code == 401
