from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class TicketChannel(str, Enum):
    email = "email"
    web = "web"
    chat = "chat"
    api = "api"


class TicketStatus(str, Enum):
    received = "received"


class TicketCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=20_000)
    customer_id: str = Field(min_length=1, max_length=100)
    channel: TicketChannel = TicketChannel.web


class TicketAccepted(BaseModel):
    ticket_id: UUID = Field(default_factory=uuid4)
    workflow_execution_id: UUID | None = None
    status: TicketStatus = TicketStatus.received
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TicketDetail(TicketAccepted):
    subject: str
    message: str
    customer_id: str
    channel: TicketChannel
    resolution_status: str = "open"
    resolution_note: str | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None


class KnowledgeDocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=500)
    category: str = Field(default="general", min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=100_000)


class KnowledgeDocumentAccepted(BaseModel):
    document_id: UUID
    title: str
    source: str
    chunk_count: int


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2_000)
    limit: int = Field(default=5, ge=1, le=20)


class KnowledgeSearchResult(BaseModel):
    chunk_id: UUID
    document_id: UUID
    title: str
    source: str
    category: str
    content: str
    score: float
    matched_terms: list[str]


class KnowledgeSearchResponse(BaseModel):
    query: str
    results: list[KnowledgeSearchResult]


class TriageRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=20_000)


class TriageResponse(BaseModel):
    category: str
    priority: str
    confidence: float
    category_scores: dict[str, int]
    reason_codes: list[str]
    requires_human_review: bool


class PolicyCheckRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=20_000)
    proposed_action: str | None = Field(default=None, max_length=500)


class PolicyCheckResponse(BaseModel):
    decision: str
    requires_human_review: bool
    block_automated_action: bool
    reason_codes: list[str]


class DraftRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=300)
    message: str = Field(min_length=1, max_length=20_000)
    limit: int = Field(default=3, ge=1, le=10)


class DraftCitation(BaseModel):
    chunk_id: UUID
    document_id: UUID
    title: str
    source: str
    score: float


class DraftResponse(BaseModel):
    status: str
    reason: str
    generation_mode: str
    draft: str | None
    citations: list[DraftCitation]
    triage: TriageResponse
    policy: PolicyCheckResponse


class ReviewDecision(str, Enum):
    approve = "approve"
    edit = "edit"
    reject = "reject"
    escalate = "escalate"


class ReviewItem(BaseModel):
    review_id: UUID
    ticket_id: UUID
    subject: str
    customer_id: str
    draft: str | None
    citations: list[DraftCitation]
    review_reason: str | None = None
    status: str
    created_at: datetime


class ReviewQueueResponse(BaseModel):
    items: list[ReviewItem]


class ReviewDecisionRequest(BaseModel):
    decision: ReviewDecision
    reviewer: str = Field(min_length=1, max_length=100)
    edited_response: str | None = Field(default=None, max_length=20_000)
    note: str | None = Field(default=None, max_length=2_000)


class ReviewDecisionResponse(BaseModel):
    review_id: UUID
    ticket_id: UUID
    status: str
    decision: ReviewDecision
    reviewer: str
    final_response: str | None
    note: str | None
    decided_at: datetime


class MetricsSummary(BaseModel):
    tickets_total: int
    reviews_total: int
    pending_reviews: int
    decided_reviews: int
    reviews_by_status: dict[str, int]
    approval_rate: float
    edit_rate: float
    rejection_rate: float
    escalation_rate: float
    open_tickets: int
    resolved_tickets: int
    resolution_rate: float
    queued_outbound: int
    simulated_deliveries: int



class TicketResolutionRequest(BaseModel):
    resolved: bool
    resolved_by: str = Field(min_length=1, max_length=100)
    note: str = Field(min_length=1, max_length=2_000)


class TicketResolutionResponse(BaseModel):
    ticket_id: UUID
    resolution_status: str
    resolution_note: str
    resolved_by: str
    resolved_at: datetime | None


class OutboxItem(BaseModel):
    outbox_id: UUID
    review_id: UUID
    ticket_id: UUID
    customer_id: str
    message: str
    status: str
    delivery_mode: str
    created_at: datetime
    delivered_at: datetime | None = None
    delivered_by: str | None = None


class OutboxQueueResponse(BaseModel):
    items: list[OutboxItem]


class SimulatedDeliveryRequest(BaseModel):
    delivered_by: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)


class SimulatedDeliveryResponse(BaseModel):
    outbox_id: UUID
    status: str
    delivery_mode: str
    delivered_at: datetime
    delivered_by: str
    note: str | None = None



class AuditEvent(BaseModel):
    event_id: UUID
    actor_subject: str
    action: str
    resource_type: str
    resource_id: str
    outcome: str
    metadata: dict[str, str | int | float | bool | None]
    created_at: datetime


class AuditEventListResponse(BaseModel):
    events: list[AuditEvent]
    limit: int


class WorkflowStageUpdate(BaseModel):
    stage: str = Field(pattern=r"^(triage|retrieval|drafting|policy_check|human_review|outbox|resolution)$")
    status: str = Field(pattern=r"^(started|succeeded|failed)$")
    error_code: str | None = Field(default=None, min_length=1, max_length=80)


class WorkflowExecutionResponse(BaseModel):
    execution_id: UUID
    ticket_id: UUID
    status: str
    current_stage: str
    retry_count: int
    started_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    error_code: str | None = None
    events: list[dict] = Field(default_factory=list)


class WorkflowMetricsResponse(BaseModel):
    executions_by_status: dict[str, int]
    failures_by_stage: list[dict]
