from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ticket_intake_accepts_valid_ticket():
    response = client.post(
        "/tickets",
        json={
            "subject": "Unable to access my account",
            "message": "I reset my password but still cannot sign in.",
            "customer_id": "demo-customer-001",
            "channel": "web",
        },
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "received"
    assert body["ticket_id"]


def test_ticket_intake_rejects_empty_message():
    response = client.post(
        "/tickets",
        json={
            "subject": "Billing question",
            "message": "",
            "customer_id": "demo-customer-002",
        },
    )
    assert response.status_code == 422
