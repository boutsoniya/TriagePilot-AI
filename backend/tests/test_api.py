"""API regression tests for ticket intake, retrieval, triage, policy, and drafting."""

import json
import sqlite3
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture(autouse=True)
def configure_test_tokens(monkeypatch):
    monkeypatch.setenv("TRIAGEPILOT_API_TOKENS", json.dumps({
        "test-admin-token-00000000000000000000000000000000": {"subject": "test-admin", "role": "admin", "tenant_id": "tenant-alpha"},
        "test-reviewer-token-00000000000000000000000000000000": {"subject": "verified-reviewer", "role": "reviewer", "tenant_id": "tenant-alpha"},
        "test-viewer-token-00000000000000000000000000000000": {"subject": "read-only-viewer", "role": "viewer", "tenant_id": "tenant-alpha"},
        "test-beta-token-00000000000000000000000000000000": {"subject": "beta-admin", "role": "admin", "tenant_id": "tenant-beta"},
        "test-integration-token-00000000000000000000000000000000": {"subject": "integration-a", "role": "integration", "tenant_id": "tenant-alpha"},
    }))


client = TestClient(app, headers={"Authorization": "Bearer test-admin-token-00000000000000000000000000000000"})


def isolate_database(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_triagepilot.db"))


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_check_initializes_and_queries_database(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "triagepilot-api",
        "database": "ok",
    }


def test_readiness_check_returns_503_when_database_path_is_unavailable(monkeypatch, tmp_path):
    blocked_parent = tmp_path / "not-a-directory"
    blocked_parent.write_text("not a directory")
    monkeypatch.setenv("DATABASE_PATH", str(blocked_parent / "triagepilot.db"))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is not ready"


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
    fetched = client.get(f"/tickets/{accepted['ticket_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["subject"] == payload["subject"]


def test_ticket_intake_rejects_empty_message(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/tickets",
        json={"subject": "Billing question", "message": "", "customer_id": "demo-002"},
    )
    assert response.status_code == 422


def test_unknown_ticket_returns_404():
    response = client.get("/tickets/00000000-0000-0000-0000-000000000000")
    assert response.status_code == 404


def test_invalid_ticket_id_returns_422():
    response = client.get("/tickets/not-a-uuid")
    assert response.status_code == 422


def test_knowledge_document_ingestion_and_search(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    document = {
        "title": "Password reset policy",
        "source": "help-center/password-reset",
        "category": "account_access",
        "content": (
            "If a customer cannot sign in after resetting their password, "
            "ask them to verify the email address and check whether the reset link expired. "
            "Never ask customers to share their password or one-time code."
        ),
    }
    ingested = client.post("/knowledge/documents", json=document)
    assert ingested.status_code == 201
    assert ingested.json()["chunk_count"] >= 1

    response = client.post(
        "/knowledge/search",
        json={"query": "password reset cannot sign in", "limit": 3},
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert results
    assert results[0]["title"] == "Password reset policy"
    assert "resetting their password" in results[0]["content"]


def test_knowledge_search_empty_for_unmatched_query(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/knowledge/search",
        json={"query": "quantum telescope", "limit": 5},
    )
    assert response.status_code == 200
    assert response.json()["results"] == []


def test_triage_classifies_account_access(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/triage",
        json={"subject": "Password reset", "message": "I cannot sign in after reset."},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["category"] == "account_access"
    assert body["confidence"] > 0
    assert body["requires_human_review"] is False


def test_triage_escalates_security_signal():
    response = client.post(
        "/triage",
        json={"subject": "Possible account takeover", "message": "I see a suspicious login."},
    )
    assert response.status_code == 200
    assert response.json()["priority"] == "high"
    assert response.json()["requires_human_review"] is True


def test_policy_blocks_refund_action():
    response = client.post(
        "/policy/check",
        json={
            "subject": "Billing issue",
            "message": "Customer disputes a charge.",
            "proposed_action": "issue refund",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["block_automated_action"] is True
    assert body["requires_human_review"] is True
    assert body["decision"] == "block_and_review"


def test_policy_flags_credentials_for_review():
    response = client.post(
        "/policy/check",
        json={
            "subject": "Login help",
            "message": "Customer included their one-time code.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["requires_human_review"] is True
    assert "credential_or_payment_secret_mentioned" in body["reason_codes"]



def test_draft_uses_retrieved_evidence_and_returns_citation(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    ingested = client.post(
        "/knowledge/documents",
        json={
            "title": "Invoice download guidance",
            "source": "help-center/invoices",
            "category": "billing",
            "content": "To download an invoice, open the Billing page, select the relevant subscription, and choose Download invoice.",
        },
    )
    assert ingested.status_code == 201

    response = client.post(
        "/draft",
        json={
            "subject": "How can I download my invoice?",
            "message": "I need a copy of my latest subscription invoice.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "drafted"
    assert body["generation_mode"] == "extractive_template"
    assert "Download invoice" in body["draft"]
    assert body["citations"][0]["source"] == "help-center/invoices"

    audit = client.get("/audit/events?action_filter=model.draft_execution")
    assert audit.status_code == 200
    assert len(audit.json()["events"]) == 1
    metadata = audit.json()["events"][0]["metadata"]
    assert metadata["provider"] == "none"
    assert metadata["model"] == "deterministic-template"
    assert metadata["outcome"] == "not_configured"
    assert metadata["generation_mode"] == "extractive_template"
    assert metadata["latency_ms"] == 0
    assert "How can I download my invoice?" not in json.dumps(audit.json())



def test_draft_abstains_when_no_relevant_evidence(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/draft",
        json={
            "subject": "Quantum telescope calibration",
            "message": "How do I calibrate a quantum telescope?",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "abstained"
    assert body["draft"] is None
    assert body["citations"] == []


def test_draft_requires_review_for_sensitive_action(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/draft",
        json={
            "subject": "Refund request",
            "message": "Please issue a refund for my last payment.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "human_review_required"
    assert body["draft"] is None
    assert body["policy"]["block_automated_action"] is True


def test_policy_matches_hyphenated_one_time_code():
    response = client.post(
        "/policy/check",
        json={
            "subject": "Login help",
            "message": "Customer included their one-time code.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["requires_human_review"] is True
    assert "credential_or_payment_secret_mentioned" in body["reason_codes"]


def test_download_is_not_misclassified_as_urgent():
    response = client.post(
        "/triage",
        json={
            "subject": "How can I download my invoice?",
            "message": "I need a copy of my latest subscription invoice.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["priority"] == "normal"
    assert body["requires_human_review"] is False


def test_ticket_draft_enters_review_queue_and_can_be_approved(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing, select your subscription, and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Download invoice", "message": "Where can I download my invoice?",
        "customer_id": "demo-review-001",
    }).json()
    created = client.post(f"/tickets/{ticket['ticket_id']}/draft")
    assert created.status_code == 201
    review = created.json()
    assert review["status"] == "pending"
    assert len(client.get("/reviews").json()["items"]) == 1
    decision = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "approve", "reviewer": "support-agent-01",
    })
    assert decision.status_code == 200
    assert decision.json()["status"] == "approve"
    assert decision.json()["final_response"] == review["draft"]
    duplicate = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "reject", "reviewer": "support-agent-02",
    })
    assert duplicate.status_code == 409


def test_review_edit_requires_replacement_response(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Invoice download", "message": "How to download invoice?",
        "customer_id": "demo-review-002",
    }).json()
    review = client.post(f"/tickets/{ticket['ticket_id']}/draft").json()
    response = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "edit", "reviewer": "agent",
    })
    assert response.status_code == 422
    response = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "edit", "reviewer": "agent",
        "edited_response": "Please open Billing and select your invoice.",
    })
    assert response.status_code == 200
    assert response.json()["final_response"] == "Please open Billing and select your invoice."


def test_sensitive_ticket_enters_review_queue_without_unsafe_draft(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    ticket = client.post("/tickets", json={
        "subject": "Refund", "message": "Please refund my payment.",
        "customer_id": "demo-review-003",
    }).json()
    response = client.post(f"/tickets/{ticket['ticket_id']}/draft")
    assert response.status_code == 201
    review = response.json()
    assert review["status"] == "pending"
    assert review["draft"] is None
    assert "sensitive action" in review["review_reason"].lower()
    approve = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "approve", "reviewer": "agent",
    })
    assert approve.status_code == 409
    escalate = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "escalate", "reviewer": "agent",
    })
    assert escalate.status_code == 200



def test_draft_uses_gemini_when_configured_provider_returns_text(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing, select your subscription, and choose Download invoice.",
    })
    monkeypatch.setattr(
        "backend.app.drafting.generate_with_gemini",
        lambda prompt: "Open Billing, select your subscription, then choose Download invoice.",
    )
    response = client.post("/draft", json={
        "subject": "Download invoice",
        "message": "Where can I find my latest invoice?",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["generation_mode"] == "gemini_grounded"
    assert body["citations"][0]["source"] == "help-center/invoices"
    assert "Download invoice" in body["draft"]


def test_draft_falls_back_when_gemini_provider_fails(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing, select your subscription, and choose Download invoice.",
    })

    def provider_error(_prompt):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr("backend.app.drafting.generate_with_gemini", provider_error)
    response = client.post("/draft", json={
        "subject": "Download invoice",
        "message": "Where can I find my latest invoice?",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["generation_mode"] == "extractive_template"
    assert "fallback" in body["reason"].lower()
    assert "Download invoice" in body["draft"]


def test_sensitive_request_never_calls_gemini(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)

    def unexpected_call(_prompt):
        raise AssertionError("Gemini must not be called for sensitive requests")

    monkeypatch.setattr("backend.app.drafting.generate_with_gemini", unexpected_call)
    response = client.post("/draft", json={
        "subject": "Refund request",
        "message": "Please issue a refund for my payment.",
    })
    assert response.status_code == 200
    assert response.json()["status"] == "human_review_required"
    assert response.json()["draft"] is None



def test_metrics_summary_tracks_review_outcomes(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing, select your subscription, and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Download invoice", "message": "Where can I download my invoice?",
        "customer_id": "metrics-customer-001",
    }).json()
    review = client.post(f"/tickets/{ticket['ticket_id']}/draft").json()

    pending = client.get("/metrics/summary")
    assert pending.status_code == 200
    assert pending.json()["tickets_total"] == 1
    assert pending.json()["pending_reviews"] == 1
    assert pending.json()["approval_rate"] == 0.0

    decision = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "approve", "reviewer": "metrics-agent",
    })
    assert decision.status_code == 200

    summary = client.get("/metrics/summary").json()
    assert summary["reviews_total"] == 1
    assert summary["pending_reviews"] == 0
    assert summary["decided_reviews"] == 1
    assert summary["reviews_by_status"]["approve"] == 1
    assert summary["approval_rate"] == 1.0



def test_ticket_resolution_is_separate_from_review_approval(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    ticket_response = client.post("/tickets", json={
        "subject": "Cannot access invoice",
        "message": "I cannot find my latest invoice.",
        "customer_id": "resolution-customer-01",
    })
    assert ticket_response.status_code == 202
    ticket_id = ticket_response.json()["ticket_id"]

    before = client.get(f"/tickets/{ticket_id}").json()
    assert before["resolution_status"] == "open"
    assert before["resolved_at"] is None

    resolved = client.post(f"/tickets/{ticket_id}/resolution", json={
        "resolved": True,
        "resolved_by": "support-agent-01",
        "note": "Customer confirmed invoice is now accessible.",
    })
    assert resolved.status_code == 200
    assert resolved.json()["resolution_status"] == "resolved"
    assert resolved.json()["resolved_by"] == "test-admin"
    assert resolved.json()["resolved_at"] is not None

    detail = client.get(f"/tickets/{ticket_id}").json()
    assert detail["resolution_status"] == "resolved"
    assert detail["resolution_note"] == "Customer confirmed invoice is now accessible."
    assert detail["resolved_by"] == "test-admin"

    metrics = client.get("/metrics/summary").json()
    assert metrics["tickets_total"] == 1
    assert metrics["resolved_tickets"] == 1
    assert metrics["open_tickets"] == 0
    assert metrics["resolution_rate"] == 1.0

    reopened = client.post(f"/tickets/{ticket_id}/resolution", json={
        "resolved": False,
        "resolved_by": "support-agent-01",
        "note": "Customer reports the issue has returned.",
    })
    assert reopened.status_code == 200
    assert reopened.json()["resolution_status"] == "open"
    assert reopened.json()["resolved_at"] is None
    assert client.get("/metrics/summary").json()["resolution_rate"] == 0.0


def test_resolution_endpoint_returns_404_for_unknown_ticket(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post(
        "/tickets/00000000-0000-0000-0000-000000000001/resolution",
        json={
            "resolved": True,
            "resolved_by": "support-agent-01",
            "note": "Confirmed resolved.",
        },
    )
    assert response.status_code == 404


def test_approved_reply_enters_outbox_and_delivery_is_simulated(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing, select your subscription, and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Download invoice",
        "message": "Where can I download my invoice?",
        "customer_id": "outbox-customer-001",
    }).json()
    review = client.post(f"/tickets/{ticket['ticket_id']}/draft").json()
    approved = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "approve", "reviewer": "support-agent-01",
    })
    assert approved.status_code == 200

    queued = client.get("/outbox")
    assert queued.status_code == 200
    assert len(queued.json()["items"]) == 1
    item = queued.json()["items"][0]
    assert item["status"] == "queued"
    assert item["delivery_mode"] == "simulated"
    assert item["message"] == approved.json()["final_response"]
    metrics_queued = client.get("/metrics/summary").json()
    assert metrics_queued["queued_outbound"] == 1
    assert metrics_queued["simulated_deliveries"] == 0

    delivered = client.post(
        f"/outbox/{item['outbox_id']}/simulate-delivery",
        json={"delivered_by": "support-agent-01", "note": "Demo delivery event"},
    )
    assert delivered.status_code == 200
    assert delivered.json()["status"] == "delivered"
    assert delivered.json()["delivery_mode"] == "simulated"

    duplicate = client.post(
        f"/outbox/{item['outbox_id']}/simulate-delivery",
        json={"delivered_by": "support-agent-01"},
    )
    assert duplicate.status_code == 409
    assert client.get("/outbox?status_filter=queued").json()["items"] == []
    assert len(client.get("/outbox?status_filter=delivered").json()["items"]) == 1
    metrics_delivered = client.get("/metrics/summary").json()
    assert metrics_delivered["queued_outbound"] == 0
    assert metrics_delivered["simulated_deliveries"] == 1


def test_edit_decision_does_not_queue_unapproved_outbound_message(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Invoice download",
        "message": "How to download invoice?",
        "customer_id": "outbox-customer-002",
    }).json()
    review = client.post(f"/tickets/{ticket['ticket_id']}/draft").json()
    edited = client.post(f"/reviews/{review['review_id']}/decision", json={
        "decision": "edit",
        "reviewer": "support-agent-01",
        "edited_response": "Please open Billing and select your invoice.",
    })
    assert edited.status_code == 200
    assert client.get("/outbox").json()["items"] == []



def test_protected_routes_fail_closed_when_auth_is_not_configured(monkeypatch):
    monkeypatch.delenv("TRIAGEPILOT_API_TOKENS", raising=False)
    response = client.get("/reviews")
    assert response.status_code == 503


def test_protected_routes_reject_missing_or_invalid_bearer_token():
    missing = client.get("/reviews", headers={"Authorization": ""})
    invalid = client.get("/reviews", headers={"Authorization": "Bearer invalid-token"})
    assert missing.status_code == 401
    assert invalid.status_code == 401


def test_viewer_can_read_but_cannot_create_review_drafts(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    headers = {"Authorization": "Bearer test-viewer-token-00000000000000000000000000000000"}
    assert client.get("/reviews", headers=headers).status_code == 200
    ticket = client.post("/tickets", json={
        "subject": "Invoice help", "message": "Where is my invoice?",
        "customer_id": "auth-viewer-customer",
    }).json()
    denied = client.post(f"/tickets/{ticket['ticket_id']}/draft", headers=headers)
    assert denied.status_code == 403


def test_reviewer_identity_comes_from_verified_token_not_request_body(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing and choose Download invoice.",
    })
    ticket = client.post("/tickets", json={
        "subject": "Download invoice", "message": "How can I download my invoice?",
        "customer_id": "auth-reviewer-customer",
    }).json()
    review = client.post(f"/tickets/{ticket['ticket_id']}/draft").json()
    response = client.post(
        f"/reviews/{review['review_id']}/decision",
        headers={"Authorization": "Bearer test-reviewer-token-00000000000000000000000000000000"},
        json={"decision": "approve", "reviewer": "spoofed-admin"},
    )
    assert response.status_code == 200
    assert response.json()["reviewer"] == "verified-reviewer"



def test_ticket_records_are_isolated_between_tenants(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Tenant alpha ticket",
        "message": "I need help with my account.",
        "customer_id": "alpha-customer",
    })
    assert created.status_code == 202
    ticket_id = created.json()["ticket_id"]

    beta = client.get(
        f"/tickets/{ticket_id}",
        headers={"Authorization": "Bearer test-beta-token-00000000000000000000000000000000"},
    )
    assert beta.status_code == 404

    alpha = client.get(f"/tickets/{ticket_id}")
    assert alpha.status_code == 200


def test_knowledge_search_is_isolated_between_tenants(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    ingested = client.post("/knowledge/documents", json={
        "title": "Alpha billing policy",
        "source": "alpha/help/billing",
        "content": "Alpha customers can download invoices from Billing settings.",
    })
    assert ingested.status_code == 201

    alpha_results = client.post("/knowledge/search", json={"query": "download invoices"})
    beta_results = client.post(
        "/knowledge/search",
        headers={"Authorization": "Bearer test-beta-token-00000000000000000000000000000000"},
        json={"query": "download invoices"},
    )
    assert alpha_results.status_code == 200
    assert alpha_results.json()["results"]
    assert beta_results.status_code == 200
    assert beta_results.json()["results"] == []


def test_integration_role_can_create_tickets_but_cannot_read_operator_queue(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    headers = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000"}
    created = client.post("/tickets", headers=headers, json={
        "subject": "API intake",
        "message": "Need help with an invoice.",
        "customer_id": "integration-customer",
    })
    assert created.status_code == 202
    assert client.get("/reviews", headers=headers).status_code == 403



def test_auth_rejects_token_configuration_without_tenant_claim(monkeypatch):
    monkeypatch.setenv("TRIAGEPILOT_API_TOKENS", json.dumps({
        "missing-tenant": {"subject": "misconfigured", "role": "admin"}
    }))
    response = client.get("/reviews", headers={"Authorization": "Bearer missing-tenant"})
    assert response.status_code == 503
    assert response.json()["detail"] == "Operator authentication configuration is invalid"



def test_audit_log_records_ticket_creation_without_customer_content(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    ticket = client.post("/tickets", json={
        "subject": "Private customer subject",
        "message": "Private customer message must not be copied into audit metadata.",
        "customer_id": "private-customer-id",
    })
    assert ticket.status_code == 202
    ticket_id = ticket.json()["ticket_id"]

    response = client.get("/audit/events")
    assert response.status_code == 200
    events = response.json()["events"]
    assert len(events) == 1
    event = events[0]
    assert event["action"] == "ticket.created"
    assert event["resource_type"] == "ticket"
    assert event["resource_id"] == ticket_id
    assert event["actor_subject"] == "test-admin"
    assert "Private customer message" not in json.dumps(event)
    assert "private-customer-id" not in json.dumps(event)


def test_audit_log_is_tenant_scoped_and_filterable(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Alpha ticket", "message": "Need account help.",
        "customer_id": "alpha-customer",
    })
    assert created.status_code == 202

    beta_headers = {"Authorization": "Bearer test-beta-token-00000000000000000000000000000000"}
    beta_events = client.get("/audit/events", headers=beta_headers)
    assert beta_events.status_code == 200
    assert beta_events.json()["events"] == []

    alpha_events = client.get("/audit/events?action_filter=ticket.created")
    assert alpha_events.status_code == 200
    assert len(alpha_events.json()["events"]) == 1

    invalid_limit = client.get("/audit/events?limit=500")
    assert invalid_limit.status_code == 422


def test_audit_log_rejects_reviewer_role(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.get(
        "/audit/events",
        headers={"Authorization": "Bearer test-reviewer-token-00000000000000000000000000000000"},
    )
    assert response.status_code == 403



def test_audit_events_cannot_be_updated_or_deleted(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Audit immutability", "message": "Verify audit persistence.",
        "customer_id": "audit-test",
    })
    assert created.status_code == 202

    connection = sqlite3.connect(tmp_path / "test_triagepilot.db")
    with pytest.raises(sqlite3.IntegrityError, match="audit events are immutable"):
        connection.execute("UPDATE audit_events SET outcome = 'tampered'")
    with pytest.raises(sqlite3.IntegrityError, match="audit events are immutable"):
        connection.execute("DELETE FROM audit_events")
    connection.close()



def test_audit_log_supports_resource_timeline(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    first = client.post("/tickets", json={
        "subject": "First ticket", "message": "First event.",
        "customer_id": "timeline-one",
    }).json()["ticket_id"]
    client.post("/tickets", json={
        "subject": "Second ticket", "message": "Second event.",
        "customer_id": "timeline-two",
    })

    response = client.get(f"/audit/events?resource_type=ticket&resource_id={first}")
    assert response.status_code == 200
    events = response.json()["events"]
    assert len(events) == 1
    assert events[0]["resource_id"] == first
    assert events[0]["action"] == "ticket.created"



def test_ticket_intake_idempotency_replays_original_acceptance(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    headers = {"Idempotency-Key": "provider-event-123"}
    payload = {"subject": "Idempotent intake", "message": "Please help with billing.", "customer_id": "idempotent-customer"}
    first = client.post("/tickets", headers=headers, json=payload)
    replay = client.post("/tickets", headers=headers, json=payload)
    assert first.status_code == replay.status_code == 202
    assert replay.json() == first.json()
    assert client.get("/metrics/summary").json()["tickets_total"] == 1
    assert len(client.get("/audit/events").json()["events"]) == 1


def test_ticket_intake_idempotency_rejects_key_reuse_with_changed_payload(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    headers = {"Idempotency-Key": "provider-event-456"}
    first = client.post("/tickets", headers=headers, json={
        "subject": "Original", "message": "Original message.", "customer_id": "customer-1",
    })
    changed = client.post("/tickets", headers=headers, json={
        "subject": "Changed", "message": "Different message.", "customer_id": "customer-1",
    })
    assert first.status_code == 202
    assert changed.status_code == 409
    assert client.get("/metrics/summary").json()["tickets_total"] == 1


def test_ticket_idempotency_keys_are_scoped_to_tenant(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    payload = {"subject": "Tenant key", "message": "A request.", "customer_id": "tenant-customer"}
    alpha = client.post("/tickets", headers={"Idempotency-Key": "same-event"}, json=payload)
    beta = client.post("/tickets", headers={
        "Authorization": "Bearer test-beta-token-00000000000000000000000000000000", "Idempotency-Key": "same-event",
    }, json=payload)
    assert alpha.status_code == beta.status_code == 202
    assert alpha.json()["ticket_id"] != beta.json()["ticket_id"]


def test_successful_workflow_stage_cannot_be_started_again(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "No retry after success", "message": "Need help.",
        "customer_id": "workflow-success",
    }).json()
    execution_id = created["workflow_execution_id"]
    headers = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000"}
    assert client.post(f"/workflows/{execution_id}/stages", headers=headers,
                       json={"stage": "retrieval", "status": "started"}).status_code == 200
    assert client.post(f"/workflows/{execution_id}/stages", headers=headers,
                       json={"stage": "retrieval", "status": "succeeded"}).status_code == 200
    duplicate = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                            json={"stage": "retrieval", "status": "started"})
    assert duplicate.status_code == 409


def test_ticket_intake_creates_workflow_execution_and_stage_timeline(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Workflow trace", "message": "Need help with an invoice.",
        "customer_id": "workflow-customer",
    })
    assert created.status_code == 202
    accepted = created.json()
    assert accepted["workflow_execution_id"]
    status_response = client.get(f"/workflows/{accepted['workflow_execution_id']}")
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["ticket_id"] == accepted["ticket_id"]
    assert body["status"] == "running"
    assert [(event["stage"], event["status"]) for event in body["events"]] == [("intake", "succeeded")]


def test_workflow_stage_attempts_record_duration_failure_and_retry(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Workflow retry", "message": "Need help.",
        "customer_id": "workflow-retry",
    }).json()
    execution_id = created["workflow_execution_id"]
    headers = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000"}

    started = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                          json={"stage": "retrieval", "status": "started"})
    assert started.status_code == 200
    failed = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                         json={"stage": "retrieval", "status": "failed", "error_code": "RETRIEVAL_TIMEOUT"})
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"

    retry_started = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                                json={"stage": "retrieval", "status": "started"})
    assert retry_started.status_code == 200
    assert retry_started.json()["retry_count"] == 1
    completed = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                            json={"stage": "retrieval", "status": "succeeded"})
    assert completed.status_code == 200
    events = completed.json()["events"]
    assert [event["status"] for event in events if event["stage"] == "retrieval"] == [
        "started", "failed", "started", "succeeded"
    ]
    assert events[-1]["duration_ms"] is not None
    assert client.get("/metrics/workflows").json()["executions_by_status"]["running"] == 1


def test_workflow_tenant_isolation_and_role_permissions(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Tenant workflow", "message": "A request.",
        "customer_id": "tenant-workflow",
    }).json()
    execution_id = created["workflow_execution_id"]
    beta_headers = {"Authorization": "Bearer test-beta-token-00000000000000000000000000000000"}
    assert client.get(f"/workflows/{execution_id}", headers=beta_headers).status_code == 404
    reviewer_headers = {"Authorization": "Bearer test-reviewer-token-00000000000000000000000000000000"}
    denied = client.post(f"/workflows/{execution_id}/stages", headers=reviewer_headers,
                         json={"stage": "triage", "status": "started"})
    assert denied.status_code == 403


def test_workflow_stage_idempotency_replays_without_duplicate_event(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Stage event replay", "message": "Need help.",
        "customer_id": "stage-replay",
    }).json()
    execution_id = created["workflow_execution_id"]
    headers = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000", "Idempotency-Key": "retrieval-start-v1"}
    payload = {"stage": "retrieval", "status": "started"}
    first = client.post(f"/workflows/{execution_id}/stages", headers=headers, json=payload)
    replay = client.post(f"/workflows/{execution_id}/stages", headers=headers, json=payload)
    assert first.status_code == replay.status_code == 200
    assert len([e for e in replay.json()["events"] if e["stage"] == "retrieval"]) == 1


def test_workflow_stage_idempotent_replay_does_not_duplicate_audit(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Audit stage replay", "message": "Need help.",
        "customer_id": "audit-stage-replay",
    }).json()
    execution_id = created["workflow_execution_id"]
    url = f"/workflows/{execution_id}/stages"
    headers = {
        "Authorization": "Bearer test-integration-token-00000000000000000000000000000000",
        "Idempotency-Key": "audit-replay-stage-start",
    }
    payload = {"stage": "retrieval", "status": "started"}

    first = client.post(url, headers=headers, json=payload)
    replay = client.post(url, headers=headers, json=payload)

    assert first.status_code == replay.status_code == 200
    events = client.get("/audit/events?action_filter=workflow.stage_recorded").json()["events"]
    assert len(events) == 1


def test_workflow_stage_idempotency_rejects_changed_payload(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Stage key conflict", "message": "Need help.",
        "customer_id": "stage-conflict",
    }).json()
    execution_id = created["workflow_execution_id"]
    headers = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000", "Idempotency-Key": "stage-key-1"}
    first = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                        json={"stage": "retrieval", "status": "started"})
    changed = client.post(f"/workflows/{execution_id}/stages", headers=headers,
                          json={"stage": "drafting", "status": "started"})
    assert first.status_code == 200
    assert changed.status_code == 409
    body = client.get(f"/workflows/{execution_id}").json()
    assert len([e for e in body["events"] if e["stage"] == "retrieval"]) == 1
    assert len([e for e in body["events"] if e["stage"] == "drafting"]) == 0


def test_workflow_stage_retry_uses_new_idempotency_key(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    created = client.post("/tickets", json={
        "subject": "Stage retry keys", "message": "Need help.",
        "customer_id": "stage-retry",
    }).json()
    execution_id = created["workflow_execution_id"]
    base = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000"}
    start_headers = {**base, "Idempotency-Key": "retrieval-start-attempt-1"}
    fail_headers = {**base, "Idempotency-Key": "retrieval-fail-attempt-1"}
    retry_headers = {**base, "Idempotency-Key": "retrieval-start-attempt-2"}
    done_headers = {**base, "Idempotency-Key": "retrieval-success-attempt-2"}
    url = f"/workflows/{execution_id}/stages"
    assert client.post(url, headers=start_headers, json={"stage":"retrieval","status":"started"}).status_code == 200
    assert client.post(url, headers=fail_headers, json={"stage":"retrieval","status":"failed","error_code":"TIMEOUT"}).status_code == 200
    assert client.post(url, headers=retry_headers, json={"stage":"retrieval","status":"started"}).status_code == 200
    completed = client.post(url, headers=done_headers, json={"stage":"retrieval","status":"succeeded"})
    assert completed.status_code == 200
    assert completed.json()["retry_count"] == 1
    assert [e["status"] for e in completed.json()["events"] if e["stage"] == "retrieval"] == [
        "started", "failed", "started", "succeeded"
    ]


def test_ticket_intake_rejects_blank_idempotency_key(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    response = client.post("/tickets", headers={"Idempotency-Key": "   "}, json={
        "subject": "Invalid idempotency key", "message": "A request.",
        "customer_id": "invalid-key",
    })
    assert response.status_code == 422
    assert client.get("/metrics/summary").json()["tickets_total"] == 0


def test_triage_and_policy_routes_require_integration_or_admin_auth():
    payload = {"subject": "Password reset", "message": "Cannot sign in."}
    unauthenticated = {"Authorization": ""}
    assert client.post("/triage", headers=unauthenticated, json=payload).status_code == 401
    assert client.post("/policy/check", headers=unauthenticated, json=payload).status_code == 401

    integration = {"Authorization": "Bearer test-integration-token-00000000000000000000000000000000"}
    assert client.post("/triage", headers=integration, json=payload).status_code == 200
    assert client.post("/policy/check", headers=integration, json=payload).status_code == 200


def test_viewer_cannot_call_internal_triage_or_policy_routes():
    headers = {"Authorization": "Bearer test-viewer-token-00000000000000000000000000000000"}
    payload = {"subject": "Password reset", "message": "Cannot sign in."}
    assert client.post("/triage", headers=headers, json=payload).status_code == 403
    assert client.post("/policy/check", headers=headers, json=payload).status_code == 403



def test_auth_rejects_short_configured_tokens(monkeypatch):
    monkeypatch.setenv("TRIAGEPILOT_API_TOKENS", json.dumps({
        "short-token": {"subject": "admin", "role": "admin", "tenant_id": "demo"}
    }))
    response = client.get("/reviews")
    assert response.status_code == 503
    assert response.json()["detail"] == "Operator authentication configuration is invalid"


def test_auth_rejects_invalid_identity_in_any_configured_entry(monkeypatch):
    monkeypatch.setenv("TRIAGEPILOT_API_TOKENS", json.dumps({
        "a-valid-looking-token-with-more-than-32-characters": {
            "subject": "admin", "role": "admin", "tenant_id": "demo"
        },
        "another-valid-looking-token-with-more-than-32-chars": {
            "subject": "viewer", "role": "superuser", "tenant_id": "demo"
        },
    }))
    response = client.get("/reviews")
    assert response.status_code == 503



def test_review_resolution_outbox_and_metrics_are_isolated_between_tenants(monkeypatch, tmp_path):
    isolate_database(monkeypatch, tmp_path)
    beta = {"Authorization": "Bearer test-beta-token-00000000000000000000000000000000"}

    client.post("/knowledge/documents", json={
        "title": "Invoice help", "source": "help-center/invoices",
        "content": "Open Billing and choose Download invoice.",
    })
    alpha_ticket = client.post("/tickets", json={
        "subject": "Invoice download", "message": "How do I download my invoice?",
        "customer_id": "alpha-customer",
    }).json()
    alpha_review = client.post(f"/tickets/{alpha_ticket['ticket_id']}/draft").json()
    approved = client.post(f"/reviews/{alpha_review['review_id']}/decision", json={
        "decision": "approve", "reviewer": "ignored-client-value",
    })
    assert approved.status_code == 200
    alpha_outbox = client.get("/outbox").json()["items"]
    assert len(alpha_outbox) == 1

    beta_ticket = client.post("/tickets", headers=beta, json={
        "subject": "Beta ticket", "message": "A separate tenant request.",
        "customer_id": "beta-customer",
    })
    assert beta_ticket.status_code == 202
    assert client.get("/reviews", headers=beta).json()["items"] == []
    assert client.get("/outbox", headers=beta).json()["items"] == []
    beta_metrics = client.get("/metrics/summary", headers=beta).json()
    assert beta_metrics["tickets_total"] == 1
    assert beta_metrics["reviews_total"] == 0
    assert beta_metrics["queued_outbound"] == 0

    assert client.post(
        f"/reviews/{alpha_review['review_id']}/decision", headers=beta,
        json={"decision": "reject", "reviewer": "ignored-client-value"},
    ).status_code == 404
    assert client.post(
        f"/tickets/{alpha_ticket['ticket_id']}/resolution", headers=beta,
        json={"resolved": True, "resolved_by": "beta-agent", "note": "Not owned here."},
    ).status_code == 404
    assert client.post(
        f"/outbox/{alpha_outbox[0]['outbox_id']}/simulate-delivery", headers=beta,
        json={"delivered_by": "beta-agent", "note": "Not owned here."},
    ).status_code == 409

    assert client.get("/outbox").json()["items"][0]["status"] == "queued"
    assert client.get("/reviews").json()["items"] == []
