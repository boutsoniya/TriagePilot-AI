from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def isolate_database(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_triagepilot.db"))


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ticket_is_persisted_and_can_be_retrieved(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    payload = {
        "subject": "Unable to access my account",
        "message": "I reset my password but still cannot sign in.",
        "customer_id": "demo-customer-001",
        "channel": "web",
    }

    created = client.post("/tickets", json=payload)
    assert created.status_code == 202
    accepted = created.json()
    assert accepted["status"] == "received"
    assert accepted["ticket_id"]

    fetched = client.get(f"/tickets/{accepted['ticket_id']}")
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["ticket_id"] == accepted["ticket_id"]
    assert body["subject"] == payload["subject"]
    assert body["message"] == payload["message"]
    assert body["customer_id"] == payload["customer_id"]
    assert body["channel"] == payload["channel"]


def test_ticket_intake_rejects_empty_message(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/tickets",
        json={
            "subject": "Billing question",
            "message": "",
            "customer_id": "demo-customer-002",
        },
    )
    assert response.status_code == 422


def test_unknown_ticket_returns_404():
    response = client.get("/tickets/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_invalid_ticket_id_returns_422():
    response = client.get("/tickets/not-a-uuid")
    assert response.status_code == 422
