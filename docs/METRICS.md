# Product Metrics — TriagePilot AI

Metrics are defined before targets. Initial results will be measured on synthetic, labelled test cases and must not be described as production/customer outcomes.

| Metric | Definition | Why it matters |
|---|---|---|
| Intent accuracy | Correct intent predictions / evaluated tickets | Measures routing quality. |
| Intent macro-F1 | Unweighted mean F1 across intent classes | Avoids majority-class dominance. |
| Urgent recall | Correctly identified urgent tickets / all labelled urgent tickets | Missing urgent requests is costly. |
| Retrieval Recall@K | Labelled relevant passages found in top K / all labelled relevant passages | Measures evidence discovery. |
| Grounded draft rate | Drafts whose material factual claims are supported by cited passages / drafts evaluated | Measures evidence discipline. |
| Policy-gate recall | Sensitive cases correctly held for review / all sensitive cases | Measures safety of action gating. |
| Escalation precision | Correct escalations / all escalations made | Measures avoidable review load. |
| Human edit rate | Drafts materially edited / drafts reviewed | Proxy for draft usefulness; interpret with context. |
| Processing latency | Time from accepted ticket to workflow outcome; report median and p95 | Measures operational speed. |
| Cost per ticket | Model and infrastructure cost / processed tickets | Measures unit economics. |

## Reporting rules

- Publish dataset size, class distribution, and evaluation date alongside scores.
- Report per-class results and confusion matrices, not accuracy alone.
- Keep a fixed test split; do not tune prompts against the final test set.
- Track model, prompt, retrieval, and workflow versions.
- Include representative failures and limitations.
- Separate synthetic evaluation, internal dogfooding, and real customer deployment results.


## MVP operations snapshot

The API exposes `GET /metrics/summary` for the local operator dashboard. It reports total tickets, total review items, pending and decided reviews, decision counts, and approval/edit/rejection/escalation shares among decided review items.

These are workflow-volume and reviewer-decision metrics only. They are not resolution rate, customer satisfaction, saved handling time, or evidence-groundedness. The current schema does not record customer delivery or confirmed resolution, so those outcomes must not be inferred from approval.


## Resolution outcome tracking

A ticket starts with `resolution_status = open`. A support agent can record a confirmed outcome through `POST /tickets/{ticket_id}/resolution` with an agent identifier, a note describing the confirmation, and a resolved/open flag. Reopening an issue clears the resolved timestamp but preserves the latest agent and note for audit context.

The ticket detail response exposes the current resolution state. `GET /metrics/summary` now includes open tickets, resolved tickets, and resolution rate (resolved tickets / all tickets).

**Interpretation boundary:** this is an agent-recorded outcome, not an independently verified customer event. Approval of a draft does not imply that a message was sent or that the issue was resolved. Report this as an internal, manually confirmed resolution rate until customer confirmation or support-system integration is available.


## Outbound workflow counters

The operations summary also reports queued outbound replies and simulated delivery events. These counts describe the demo outbox state only. A simulated delivery is not evidence that a customer received or read a message.
