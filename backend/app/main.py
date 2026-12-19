import json
import sqlite3
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, status

from .auth import require_roles
from .rate_limit import WriteRateLimitMiddleware

from .database import (
    create_review_item, decide_review_item, find_review_item, find_ticket,
    list_review_items, save_ticket, get_review_metrics, set_ticket_resolution,
    create_outbox_item, list_outbox_items, simulate_outbox_delivery,
    append_audit_event, list_audit_events,
    create_workflow_execution, create_ticket_with_idempotency, record_workflow_stage, get_workflow_execution, get_workflow_metrics,
    initialize_database, get_connection,
)
from .drafting import create_draft
from .knowledge import ingest_document, search_knowledge
from .triage import check_policy, classify_ticket
from .schemas import (
    DraftRequest,
    DraftResponse,
    ReviewDecision,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    ReviewItem,
    ReviewQueueResponse,
    KnowledgeDocumentAccepted,
    KnowledgeDocumentCreate,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    PolicyCheckRequest,
    PolicyCheckResponse,
    TriageRequest,
    TriageResponse,
    TicketAccepted,
    TicketCreate,
    TicketDetail,
    MetricsSummary,
    TicketResolutionRequest,
    TicketResolutionResponse,
    OutboxItem,
    OutboxQueueResponse,
    SimulatedDeliveryRequest,
    SimulatedDeliveryResponse,
    AuditEvent, AuditEventListResponse,
    WorkflowStageUpdate, WorkflowExecutionResponse, WorkflowMetricsResponse,
)

app = FastAPI(
    title="TriagePilot AI API",
    description="Ticket intake and evidence retrieval API for TriagePilot AI.",
    version="0.3.0",
)
app.add_middleware(WriteRateLimitMiddleware, max_requests=300, window_seconds=60)




def record_audit(
    principal: dict, action: str, resource_type: str, resource_id: str,
    outcome: str = "success", metadata: dict | None = None,
) -> None:
    """Record action metadata only; never pass ticket text, drafts, or credentials."""
    append_audit_event(
        uuid4(), principal["tenant_id"], principal["subject"], action,
        resource_type, str(resource_id), outcome,
        json.dumps(metadata or {}, sort_keys=True),
        datetime.now(timezone.utc).isoformat(),
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "triagepilot-api"}


@app.get("/ready", tags=["system"])
def readiness() -> dict[str, str]:
    """Verify that the API can initialize and query its configured database."""
    try:
        initialize_database()
        with get_connection() as connection:
            connection.execute("SELECT 1").fetchone()
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(status_code=503, detail="Database is not ready") from exc
    return {"status": "ready", "service": "triagepilot-api", "database": "ok"}


@app.get("/auth/me", tags=["auth"])
def auth_me(principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> dict[str, str]:
    """Return the authenticated operator identity and role."""
    return {"subject": principal["subject"], "role": principal["role"]}


@app.post(
    "/tickets",
    response_model=TicketAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["tickets"],
)
def create_ticket(
    ticket: TicketCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: dict = Depends(require_roles("admin", "integration")),
) -> TicketAccepted:
    """Persist a ticket; repeated keyed requests return the original acceptance."""
    if idempotency_key is not None:
        if not idempotency_key.strip() or len(idempotency_key) > 200:
            raise HTTPException(status_code=422, detail="Idempotency-Key must contain 1 to 200 characters")
        received_at = datetime.now(timezone.utc).isoformat()
        try:
            stored, created = create_ticket_with_idempotency(
                uuid4(), uuid4(), ticket, principal["tenant_id"], idempotency_key.strip(), received_at,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        accepted = TicketAccepted(
            ticket_id=stored["ticket_id"],
            workflow_execution_id=stored.get("execution_id", stored.get("workflow_execution_id")),
            received_at=stored["received_at"],
        )
        if created:
            record_audit(principal, "ticket.created", "ticket", accepted.ticket_id,
                         metadata={"channel": ticket.channel.value})
        return accepted

    ticket_id = uuid4()
    execution_id = uuid4()
    accepted = TicketAccepted(ticket_id=ticket_id, workflow_execution_id=execution_id)
    save_ticket(ticket_id, ticket, accepted.received_at.isoformat(), principal["tenant_id"])
    create_workflow_execution(execution_id, ticket_id, principal["tenant_id"], accepted.received_at.isoformat())
    record_audit(principal, "ticket.created", "ticket", ticket_id, metadata={"channel": ticket.channel.value})
    return accepted


@app.get("/tickets/{ticket_id}", response_model=TicketDetail, tags=["tickets"])
def get_ticket(ticket_id: UUID, principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> TicketDetail:
    """Fetch a previously accepted ticket by its unique ID."""
    record = find_ticket(ticket_id, principal["tenant_id"])
    if record is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return TicketDetail(
        ticket_id=record["ticket_id"],
        subject=record["subject"],
        message=record["message"],
        customer_id=record["customer_id"],
        channel=record["channel"],
        status=record["status"],
        received_at=record["received_at"],
        resolution_status=record.get("resolution_status", "open"),
        resolution_note=record.get("resolution_note"),
        resolved_by=record.get("resolved_by"),
        resolved_at=record.get("resolved_at"),
    )


@app.post(
    "/knowledge/documents",
    response_model=KnowledgeDocumentAccepted,
    status_code=status.HTTP_201_CREATED,
    tags=["knowledge"],
)
def create_knowledge_document(document: KnowledgeDocumentCreate, principal: dict = Depends(require_roles("admin"))) -> KnowledgeDocumentAccepted:
    """Ingest an approved support document and split it into searchable chunks."""
    try:
        result = ingest_document(
            title=document.title,
            content=document.content,
            source=document.source,
            category=document.category, tenant_id=principal["tenant_id"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record_audit(principal, "knowledge.document_ingested", "knowledge_document", result["document_id"], metadata={"category": document.category})
    return KnowledgeDocumentAccepted(**result)


@app.post(
    "/knowledge/search",
    response_model=KnowledgeSearchResponse,
    tags=["knowledge"],
)
def retrieve_knowledge(request: KnowledgeSearchRequest, principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> KnowledgeSearchResponse:
    """Return ranked passages with source metadata for a support query."""
    results = search_knowledge(request.query, request.limit, principal["tenant_id"])
    return KnowledgeSearchResponse(query=request.query, results=results)



@app.post("/triage", response_model=TriageResponse, tags=["triage"])
def triage_ticket(
    request: TriageRequest, principal: dict = Depends(require_roles("admin", "integration"))
) -> TriageResponse:
    """Return explainable baseline classification and priority signals."""
    return TriageResponse(**classify_ticket(request.subject, request.message))


@app.post("/policy/check", response_model=PolicyCheckResponse, tags=["policy"])
def policy_check(
    request: PolicyCheckRequest, principal: dict = Depends(require_roles("admin", "integration"))
) -> PolicyCheckResponse:
    """Apply deterministic safety rules before any workflow action."""
    return PolicyCheckResponse(**check_policy(
        request.subject, request.message, request.proposed_action
    ))


@app.post("/draft", response_model=DraftResponse, tags=["drafting"])
def draft_response(request: DraftRequest, principal: dict = Depends(require_roles("viewer", "reviewer", "admin", "integration"))) -> DraftResponse:
    """Create a cited, evidence-grounded draft or safely abstain/escalate."""
    result = create_draft(request.subject, request.message, request.limit, principal["tenant_id"])
    if result.get("provider_outcome"):
        record_audit(principal, "model.draft_execution", "model_execution", uuid4(), metadata={
            "provider": result["provider"], "model": result["model"],
            "outcome": result["provider_outcome"], "latency_ms": result["latency_ms"],
            "generation_mode": result["generation_mode"],
        })
    return DraftResponse(**result)


@app.post("/tickets/{ticket_id}/draft", response_model=ReviewItem, status_code=status.HTTP_201_CREATED, tags=["reviews"])
def create_ticket_draft_for_review(ticket_id: UUID, principal: dict = Depends(require_roles("reviewer", "admin"))) -> ReviewItem:
    """Create a cited draft for a persisted ticket and place it in the review queue."""
    ticket = find_ticket(ticket_id, principal["tenant_id"])
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    result = create_draft(ticket["subject"], ticket["message"], tenant_id=principal["tenant_id"])
    if result.get("provider_outcome"):
        record_audit(principal, "model.draft_execution", "model_execution", uuid4(), metadata={
            "provider": result["provider"], "model": result["model"],
            "outcome": result["provider_outcome"], "latency_ms": result["latency_ms"],
            "generation_mode": result["generation_mode"],
        })
    review_id = uuid4()
    created_at = datetime.now(timezone.utc)
    create_review_item(
        review_id, ticket_id, result["draft"], json.dumps(result["citations"]),
        result["reason"] if result["draft"] is None else None, created_at.isoformat(),
    )
    record_audit(principal, "review.created", "review", review_id, metadata={"draft_available": result["draft"] is not None})
    return ReviewItem(
        review_id=review_id, ticket_id=ticket_id, subject=ticket["subject"],
        customer_id=ticket["customer_id"], draft=result["draft"],
        citations=result["citations"],
        review_reason=result["reason"] if result["draft"] is None else None,
        status="pending", created_at=created_at,
    )


@app.get("/reviews", response_model=ReviewQueueResponse, tags=["reviews"])
def get_review_queue(status_filter: str = "pending", principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> ReviewQueueResponse:
    """List review items by status."""
    allowed = {"pending", "approve", "edit", "reject", "escalate"}
    if status_filter not in allowed:
        raise HTTPException(status_code=422, detail="Unsupported review status")
    items = [
        ReviewItem(
            review_id=row["review_id"], ticket_id=row["ticket_id"],
            subject=row["subject"], customer_id=row["customer_id"],
            draft=row["draft"] or None, citations=json.loads(row["citations_json"]),
            review_reason=row["review_reason"], status=row["status"], created_at=row["created_at"],
        )
        for row in list_review_items(status_filter, principal["tenant_id"])
    ]
    return ReviewQueueResponse(items=items)


@app.post("/reviews/{review_id}/decision", response_model=ReviewDecisionResponse, tags=["reviews"])
def decide_review(review_id: UUID, request: ReviewDecisionRequest, principal: dict = Depends(require_roles("reviewer", "admin"))) -> ReviewDecisionResponse:
    """Record a reviewer decision; approval does not send a customer message."""
    existing = find_review_item(review_id, principal["tenant_id"])
    if existing is None:
        raise HTTPException(status_code=404, detail="Review item not found")
    if existing["status"] != "pending":
        raise HTTPException(status_code=409, detail="Review item has already been decided")
    if request.decision == ReviewDecision.edit and not request.edited_response:
        raise HTTPException(status_code=422, detail="edited_response is required for edit")
    if request.decision == ReviewDecision.approve and not existing["draft"]:
        raise HTTPException(status_code=409, detail="This item has no draft to approve; edit, reject, or escalate it.")
    final_response = (
        request.edited_response if request.decision == ReviewDecision.edit
        else existing["draft"] if request.decision == ReviewDecision.approve
        else None
    )
    decided_at = datetime.now(timezone.utc)
    updated = decide_review_item(
        review_id, principal["tenant_id"], request.decision.value, principal["subject"],
        final_response, request.note, decided_at.isoformat(),
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Review item has already been decided")
    record_audit(principal, "review.decided", "review", review_id, metadata={"decision": request.decision.value})
    if request.decision == ReviewDecision.approve:
        create_outbox_item(
            uuid4(), review_id, UUID(updated["ticket_id"]),
            updated["customer_id"], updated["final_response"],
            decided_at.isoformat(),
        )
    return ReviewDecisionResponse(
        review_id=review_id, ticket_id=updated["ticket_id"],
        status=updated["status"], decision=updated["decision"],
        reviewer=updated["reviewer"], final_response=updated["final_response"],
        note=updated["note"], decided_at=updated["decided_at"],
    )



@app.get("/metrics/summary", response_model=MetricsSummary, tags=["metrics"])
def metrics_summary(principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> MetricsSummary:
    """Return aggregate ticket and human-review outcomes for the operator dashboard."""
    metrics = get_review_metrics(principal["tenant_id"])
    by_status = metrics["reviews_by_status"]
    decided = sum(count for status_name, count in by_status.items() if status_name != "pending")
    approvals = by_status.get("approve", 0)
    edits = by_status.get("edit", 0)
    rejections = by_status.get("reject", 0)
    escalations = by_status.get("escalate", 0)

    def rate(value: int) -> float:
        return round(value / decided, 3) if decided else 0.0

    return MetricsSummary(
        tickets_total=metrics["tickets_total"],
        reviews_total=metrics["reviews_total"],
        pending_reviews=by_status.get("pending", 0),
        decided_reviews=decided,
        reviews_by_status=by_status,
        approval_rate=rate(approvals),
        edit_rate=rate(edits),
        rejection_rate=rate(rejections),
        escalation_rate=rate(escalations),
        open_tickets=metrics["tickets_total"] - metrics["resolved_tickets"],
        resolved_tickets=metrics["resolved_tickets"],
        resolution_rate=round(metrics["resolved_tickets"] / metrics["tickets_total"], 3) if metrics["tickets_total"] else 0.0,
        queued_outbound=metrics["queued_outbound"],
        simulated_deliveries=metrics["simulated_deliveries"],
    )


@app.post(
    "/tickets/{ticket_id}/resolution",
    response_model=TicketResolutionResponse,
    tags=["tickets"],
)
def record_ticket_resolution(
    ticket_id: UUID, request: TicketResolutionRequest, principal: dict = Depends(require_roles("reviewer", "admin"))
) -> TicketResolutionResponse:
    """Record an explicit agent-confirmed resolution outcome; this does not send a message."""
    resolved_at = datetime.now(timezone.utc).isoformat() if request.resolved else None
    updated = set_ticket_resolution(
        ticket_id, principal["tenant_id"], request.resolved, principal["subject"],
        request.note, resolved_at,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    record_audit(principal, "ticket.resolution_recorded", "ticket", ticket_id, metadata={"resolution_status": updated["resolution_status"]})
    return TicketResolutionResponse(
        ticket_id=ticket_id,
        resolution_status=updated["resolution_status"],
        resolution_note=updated["resolution_note"],
        resolved_by=updated["resolved_by"],
        resolved_at=updated["resolved_at"],
    )


@app.get("/outbox", response_model=OutboxQueueResponse, tags=["outbox"])
def get_outbox(status_filter: str = "queued", principal: dict = Depends(require_roles("viewer", "reviewer", "admin"))) -> OutboxQueueResponse:
    """List outbound messages waiting for simulated delivery."""
    if status_filter not in {"queued", "delivered"}:
        raise HTTPException(status_code=422, detail="status_filter must be queued or delivered")
    items = []
    for row in list_outbox_items(status_filter, principal["tenant_id"]):
        items.append(OutboxItem(
            outbox_id=row["outbox_id"],
            review_id=row["review_id"],
            ticket_id=row["ticket_id"],
            customer_id=row["customer_id"],
            message=row["message"],
            status=row["status"],
            delivery_mode=row["delivery_mode"],
            created_at=row["created_at"],
            delivered_at=row["delivered_at"],
            delivered_by=row["delivered_by"],
        ))
    return OutboxQueueResponse(items=items)


@app.post(
    "/outbox/{outbox_id}/simulate-delivery",
    response_model=SimulatedDeliveryResponse,
    tags=["outbox"],
)
def mark_simulated_delivery(
    outbox_id: UUID, request: SimulatedDeliveryRequest, principal: dict = Depends(require_roles("reviewer", "admin"))
) -> SimulatedDeliveryResponse:
    """Record a simulated delivery event; no email/chat/API provider is contacted."""
    delivered_at = datetime.now(timezone.utc).isoformat()
    updated = simulate_outbox_delivery(
        outbox_id, principal["tenant_id"], principal["subject"], request.note, delivered_at,
    )
    if updated is None:
        raise HTTPException(
            status_code=409,
            detail="Outbox item not found, already delivered, or not in simulated mode",
        )
    record_audit(principal, "outbox.simulated_delivery", "outbox", outbox_id, metadata={"delivery_mode": updated["delivery_mode"]})
    return SimulatedDeliveryResponse(
        outbox_id=outbox_id,
        status=updated["status"],
        delivery_mode=updated["delivery_mode"],
        delivered_at=updated["delivered_at"],
        delivered_by=updated["delivered_by"],
        note=updated["delivery_note"],
    )



@app.get("/audit/events", response_model=AuditEventListResponse, tags=["audit"])
def get_audit_events(
    limit: int = 50,
    action_filter: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    principal: dict = Depends(require_roles("admin", "viewer")),
) -> AuditEventListResponse:
    """Return minimal audit metadata for the authenticated tenant."""
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 200")
    if action_filter and (len(action_filter) > 100 or not action_filter.replace(".", "").replace("_", "").isalnum()):
        raise HTTPException(status_code=422, detail="Invalid action_filter")
    if resource_type and (len(resource_type) > 50 or not resource_type.replace("_", "").isalnum()):
        raise HTTPException(status_code=422, detail="Invalid resource_type")
    if resource_id and len(resource_id) > 100:
        raise HTTPException(status_code=422, detail="Invalid resource_id")
    rows = list_audit_events(principal["tenant_id"], limit, action_filter, resource_type, resource_id)
    events = [
        AuditEvent(
            event_id=row["event_id"], actor_subject=row["actor_subject"],
            action=row["action"], resource_type=row["resource_type"],
            resource_id=row["resource_id"], outcome=row["outcome"],
            metadata=json.loads(row["metadata_json"]), created_at=row["created_at"],
        )
        for row in rows
    ]
    return AuditEventListResponse(events=events, limit=limit)



@app.get("/workflows/{execution_id}", response_model=WorkflowExecutionResponse, tags=["workflows"])
def workflow_status(
    execution_id: UUID,
    principal: dict = Depends(require_roles("viewer", "reviewer", "admin")),
) -> WorkflowExecutionResponse:
    """Return a tenant-scoped execution summary and immutable stage timeline."""
    result = get_workflow_execution(execution_id, principal["tenant_id"])
    if result is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    return WorkflowExecutionResponse(**result)


@app.post("/workflows/{execution_id}/stages", response_model=WorkflowExecutionResponse, tags=["workflows"])
def update_workflow_stage(
    execution_id: UUID,
    request: WorkflowStageUpdate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: dict = Depends(require_roles("integration", "admin")),
) -> WorkflowExecutionResponse:
    """Record a workflow stage transition; retries are separate append-only attempts."""
    if idempotency_key is not None and (not idempotency_key.strip() or len(idempotency_key) > 200):
        raise HTTPException(status_code=422, detail="Idempotency-Key must contain 1 to 200 characters")
    if request.status == "failed" and not request.error_code:
        raise HTTPException(status_code=422, detail="error_code is required for failed stages")
    if request.status != "failed" and request.error_code:
        raise HTTPException(status_code=422, detail="error_code is only valid for failed stages")
    try:
        result = record_workflow_stage(
            execution_id, principal["tenant_id"], request.stage, request.status,
            datetime.now(timezone.utc).isoformat(), request.error_code,
            idempotency_key.strip() if idempotency_key else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    replayed = result.pop("_idempotent_replay", False)
    if not replayed:
        record_audit(principal, "workflow.stage_recorded", "workflow_execution", execution_id,
                     metadata={"stage": request.stage, "status": request.status, "error_code": request.error_code})
    detailed = get_workflow_execution(execution_id, principal["tenant_id"])
    return WorkflowExecutionResponse(**detailed)


@app.get("/metrics/workflows", response_model=WorkflowMetricsResponse, tags=["metrics"])
def workflow_metrics(
    principal: dict = Depends(require_roles("viewer", "reviewer", "admin")),
) -> WorkflowMetricsResponse:
    """Return tenant-scoped workflow completion and failure aggregates."""
    return WorkflowMetricsResponse(**get_workflow_metrics(principal["tenant_id"]))
