from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, status

from .database import find_ticket, save_ticket
from .drafting import create_draft
from .knowledge import ingest_document, search_knowledge
from .triage import check_policy, classify_ticket
from .schemas import (
    DraftRequest,
    DraftResponse,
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
)

app = FastAPI(
    title="TriagePilot AI API",
    description="Ticket intake and evidence retrieval API for TriagePilot AI.",
    version="0.3.0",
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "triagepilot-api"}


@app.post(
    "/tickets",
    response_model=TicketAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["tickets"],
)
def create_ticket(ticket: TicketCreate) -> TicketAccepted:
    """Validate and persist a support ticket."""
    ticket_id = uuid4()
    accepted = TicketAccepted(ticket_id=ticket_id)
    save_ticket(ticket_id, ticket, accepted.received_at.isoformat())
    return accepted


@app.get("/tickets/{ticket_id}", response_model=TicketDetail, tags=["tickets"])
def get_ticket(ticket_id: UUID) -> TicketDetail:
    """Fetch a previously accepted ticket by its unique ID."""
    record = find_ticket(ticket_id)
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
    )


@app.post(
    "/knowledge/documents",
    response_model=KnowledgeDocumentAccepted,
    status_code=status.HTTP_201_CREATED,
    tags=["knowledge"],
)
def create_knowledge_document(document: KnowledgeDocumentCreate) -> KnowledgeDocumentAccepted:
    """Ingest an approved support document and split it into searchable chunks."""
    try:
        result = ingest_document(
            title=document.title,
            content=document.content,
            source=document.source,
            category=document.category,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return KnowledgeDocumentAccepted(**result)


@app.post(
    "/knowledge/search",
    response_model=KnowledgeSearchResponse,
    tags=["knowledge"],
)
def retrieve_knowledge(request: KnowledgeSearchRequest) -> KnowledgeSearchResponse:
    """Return ranked passages with source metadata for a support query."""
    results = search_knowledge(request.query, request.limit)
    return KnowledgeSearchResponse(query=request.query, results=results)



@app.post("/triage", response_model=TriageResponse, tags=["triage"])
def triage_ticket(request: TriageRequest) -> TriageResponse:
    """Return explainable baseline classification and priority signals."""
    return TriageResponse(**classify_ticket(request.subject, request.message))


@app.post("/policy/check", response_model=PolicyCheckResponse, tags=["policy"])
def policy_check(request: PolicyCheckRequest) -> PolicyCheckResponse:
    """Apply deterministic safety rules before any workflow action."""
    return PolicyCheckResponse(**check_policy(
        request.subject, request.message, request.proposed_action
    ))


@app.post("/draft", response_model=DraftResponse, tags=["drafting"])
def draft_response(request: DraftRequest) -> DraftResponse:
    """Create a cited, evidence-grounded draft or safely abstain/escalate."""
    result = create_draft(request.subject, request.message, request.limit)
    return DraftResponse(**result)
