# Product Requirements Document — TriagePilot AI

- **Status:** MVP definition
- **Product:** TriagePilot AI
- **Working tagline:** From support request to verified resolution.
- **Primary user:** Customer-support agent / support operations lead
- **Initial environment:** Synthetic SaaS support tickets and a controlled demo knowledge base

## 1. Problem

Support agents spend time repeatedly understanding incoming requests, assigning categories and urgency, locating the correct policy or troubleshooting steps, composing replies, and deciding whether a request needs escalation. Generic chat interfaces do not reliably complete this operational sequence or preserve an auditable decision trail.

TriagePilot proposes a controlled workflow that assists with these steps while keeping sensitive decisions reviewable by a person.

## 2. Target users

### Primary: Support agent
Needs a concise ticket summary, suggested category and priority, relevant source passages, a draft reply, and a clear next action.

### Secondary: Support manager
Needs visibility into queue health, escalation reasons, policy adherence, quality, and where automation is failing.

## 3. Jobs to be done

- When a ticket arrives, help me understand what the customer needs and how urgent it is.
- When I investigate a request, show me the exact knowledge-base evidence relevant to it.
- When a response can be safely drafted, give me an editable, evidence-grounded draft.
- When a request is risky, ambiguous, unsupported, or policy-sensitive, route it to a human with the reason clearly stated.
- After a decision, retain enough context to audit and evaluate the workflow.

## 4. MVP scope

### In scope
- Accept a structured support ticket through an API.
- Validate and normalize ticket fields.
- Classify intent and priority into a documented taxonomy.
- Retrieve relevant passages from a small, controlled knowledge base.
- Draft a response that references retrieved source IDs.
- Run deterministic checks for missing evidence and approval-required action categories.
- Produce one of: `draft_ready`, `needs_human_review`, or `escalated`.
- Record workflow status and structured reason codes.
- Evaluate the workflow against a versioned synthetic golden set.

### Out of scope for the first MVP
- Sending customer emails automatically.
- Issuing refunds, changing subscriptions, or modifying account access.
- Connecting to a real company's production helpdesk.
- Training or fine-tuning a foundation model.
- Claiming autonomous resolution or business impact before measured evidence exists.

## 5. Ticket taxonomy (initial)

**Intent:** `billing`, `technical_issue`, `account_access`, `subscription`, `how_to`, `other`.

**Priority:** `low`, `normal`, `high`, `urgent`.

**Workflow outcome:** `draft_ready`, `needs_human_review`, `escalated`.

Taxonomies are versioned and may be revised after reviewing test cases.

## 6. Functional requirements

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-01 | Ticket intake | Valid ticket is accepted; malformed input returns a clear validation error. |
| FR-02 | Triage | Output contains intent, priority, rationale, and uncertainty/review signal. |
| FR-03 | Evidence retrieval | Retrieved passages retain document ID, title, and passage reference. |
| FR-04 | Drafting | Draft is based on retrieved evidence and identifies missing information rather than inventing policy. |
| FR-05 | Policy gate | Refund, account-access, and other configured sensitive actions require human approval. |
| FR-06 | Escalation | Ambiguous, urgent, unsupported, or policy-conflicting cases can be routed to a person. |
| FR-07 | Audit trail | Store ticket ID, workflow version, evidence references, outcome, and reviewer decision when present. |
| FR-08 | Evaluation | Run fixed golden cases and report metric definitions and failure examples. |

## 7. Non-functional requirements

- **Security:** secrets are environment variables; no real customer data in fixtures.
- **Privacy:** retain only data needed for the workflow; define retention before production use.
- **Reliability:** external calls have timeouts and bounded retries; failures fail closed to review.
- **Explainability:** show evidence and reason codes, not just a confidence score.
- **Latency/cost:** record per-stage duration and model usage when available; establish baselines before targets.
- **Maintainability:** typed schemas, modular services, tests, and versioned workflows.

## 8. Human-in-the-loop policy

Human approval is mandatory before any refund, credit, subscription modification, account recovery/access change, or external customer message is executed. Human review is also required when evidence is absent, sources conflict, the ticket is urgent, or the system cannot confidently map the request to the supported taxonomy.

The MVP may draft and recommend an action; it must not execute these actions.

## 9. Success measures

Primary quality measures:
- Intent classification accuracy / macro-F1.
- Priority classification accuracy and urgent-case recall.
- Retrieval Recall@K on labelled evidence cases.
- Grounded draft rate (all material claims supported by retrieved evidence).
- Policy-gate recall (sensitive cases correctly held for review).
- Escalation precision and recall.

Operational measures:
- Median and p95 processing latency.
- Cost per processed ticket.
- Human edit / rejection rate.
- Review rate and reason distribution.

No numerical success target is asserted until a baseline is measured on the golden dataset.

## 10. MVP release criteria

- API validates tickets and returns typed results.
- Sensitive actions cannot bypass the approval gate in tested paths.
- Every generated draft has evidence references or is blocked.
- Golden dataset and evaluation script are versioned.
- Known limitations and failure cases are documented.
- Demo uses synthetic data and clearly labels simulated integrations.
