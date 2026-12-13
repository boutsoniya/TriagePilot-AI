# User Journey — TriagePilot AI

## Primary journey: support agent

1. **Ticket arrives.** The agent sees the original subject, message, channel, and received time.
2. **Triage appears.** TriagePilot suggests an intent and priority with a short rationale. The agent can correct it.
3. **Evidence is retrieved.** The interface lists relevant knowledge passages with document title and passage reference. If nothing useful is found, the system says so.
4. **Draft is prepared.** The agent receives an editable response. Material policy claims link to supporting evidence.
5. **Gate determines next step.**
   - Supported, low-risk request: draft is ready for agent review.
   - Refund/account/subscription action or uncertainty: human approval is required.
   - Urgent, conflicting, or unsupported case: escalation is recommended.
6. **Agent decides.** The agent edits, approves, rejects, or escalates. The MVP never sends the message or executes a sensitive action automatically.
7. **Outcome is recorded.** The system stores reason codes, evidence references, and reviewer feedback for audit and evaluation.

## Manager journey

- Inspect volume by intent and priority.
- Review escalation and approval reasons.
- Identify low-evidence or high-edit categories.
- Compare workflow versions on the same golden test set.
- Decide whether a workflow change is safe to release.

## Key UX principles

- Show the original customer request beside the generated summary.
- Make sources inspectable; do not hide evidence behind a generic confidence score.
- Make uncertainty and missing evidence explicit.
- Use clear states: Received, Processing, Draft ready, Needs review, Escalated, Failed.
- Keep the human action and reason visible in the audit history.
