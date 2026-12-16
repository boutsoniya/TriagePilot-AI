# n8n workflow setup

The exported workflow in `workflows/triagepilot-ticket-intake.json` provides a starter orchestration:

1. Receive a ticket through a webhook.
2. Persist it through the FastAPI `POST /tickets` endpoint.
3. Call `POST /triage`.
4. Route tickets marked for human review to a handoff response without drafting.
5. For other tickets, call `POST /draft` and return its cited draft or abstention result.

## Import and configure

1. In n8n, choose **Import from File** and select `workflows/triagepilot-ticket-intake.json`.
2. Set the environment variable `TRIAGEPILOT_API_URL` on the n8n instance to the reachable base URL of the FastAPI service, without a trailing slash (for example, `https://your-api.example.com`).
3. Ensure the n8n runtime is allowed to access that API. If the API is private, configure network access rather than exposing it publicly.
4. Test with a JSON webhook body containing `subject`, `message`, and `customer_id`; `channel` is optional.
5. Activate the workflow only after testing the webhook and API connectivity.

The workflow is exported inactive and contains no credentials or secrets. The human-review branch is currently a handoff response, not a staffed approval queue or an approval UI. No customer message is sent by this workflow. API errors should be monitored in n8n execution history.

## Sample webhook payload

```json
{
  "subject": "How can I download my invoice?",
  "message": "I need a copy of my latest subscription invoice.",
  "customer_id": "demo-customer-001",
  "channel": "web"
}
```

## Current limitations

- Triage and drafting use deterministic rules and lexical retrieval.
- Draft text is an extractive template grounded in retrieved passages.
- Human review is signalled but not yet captured as an approve/edit/reject decision.
- Add authentication between n8n and the API before using this beyond a local demo.


## Tenant integration authentication

The exported workflow now sends a bearer token on ticket intake and draft-generation requests. Configure these n8n environment variables before activating it:

- `TRIAGEPILOT_API_URL`: base URL of the FastAPI service.
- `TRIAGEPILOT_API_TOKEN`: a dedicated `integration` role token for the tenant, with `subject`, `role`, and `tenant_id` configured in the API's `TRIAGEPILOT_API_TOKENS`.

Use a different integration token per tenant. The integration role can create tickets and generate tenant-scoped drafts but cannot access reviewer queues or make reviewer decisions. Keep the workflow inactive until these values are configured.


## Workflow execution telemetry

The exported workflow now reports its main orchestration stages to the backend execution timeline:

- Ticket intake is recorded automatically by `POST /tickets`, which returns `workflow_execution_id`.
- The workflow records triage start and completion.
- The human-review branch records a human-review handoff stage.
- The non-review branch records drafting start and completion around `POST /draft`.

All stage updates call `POST /workflows/{execution_id}/stages` with the dedicated integration bearer token. The backend stores attempts and durations without recording ticket text or generated drafts in stage-event metadata. A failed HTTP/API node will appear in n8n's execution history; configure n8n error handling and operational alerts before production use.

The dashboard's **Workflow execution monitor** accepts the execution ID returned by ticket intake and displays its stage timeline, retries, errors, and tenant-scoped workflow metrics.

This is workflow instrumentation, not a claim that the exported workflow is deployed or active. The export remains inactive until imported, configured, and tested in an actual n8n instance. Retrieval is currently part of the `/draft` request and is not separately timed by this starter workflow.


## Duplicate stage-event protection

Stage updates may include an `Idempotency-Key` header (1–200 characters). Keys are scoped to the tenant and workflow execution. Replaying the same key with the same stage, status, and error code returns the current execution without appending a duplicate event. Reusing that key for a different update returns HTTP 409. The key record and stage event are committed atomically.

The exported workflow derives every stage-transition key from the backend workflow execution ID, stage, transition, and n8n `$execution.id`. Repeated delivery within the same n8n execution is therefore idempotent, while a fresh n8n execution creates a distinct attempt. The `Persist Ticket` key deliberately remains based on the upstream provider event ID, so replaying the same webhook event reuses the original ticket and workflow execution. To retry after fixing the cause, resubmit the same provider event with the same `x-idempotency-key` (or `event_id`) so the backend execution is reused but the new n8n execution ID records a fresh stage attempt. Do not change the provider event key for a retry.


## Webhook delivery idempotency

For reliable provider retries, send a stable event identifier with every webhook request. The workflow's **Persist Ticket** node forwards the incoming `x-idempotency-key` header, falling back to `body.event_id`, as the API's `Idempotency-Key`. The value must remain identical across retries of the same provider event and must be different for distinct events. Do not use a timestamp or a newly generated random value per delivery.

Example webhook body:

```json
{
  "event_id": "support-provider-event-84721",
  "subject": "Cannot sign in",
  "message": "The password reset link has expired.",
  "customer_id": "demo-customer-12",
  "channel": "web"
}
```

Alternatively, provide `x-idempotency-key: support-provider-event-84721` as an HTTP header. Configure the upstream support platform to reuse its event ID on delivery retries. Requests without either value cannot be guaranteed idempotent and should be rejected by the upstream integration contract. The API itself keeps the key optional for backward compatibility with existing direct clients.


## API failure handling

The export now routes errors from the two business API calls to explicit failure paths:

- If `POST /triage` fails, n8n attempts to record the `triage` stage as `failed` with error code `TRIAGE_API_ERROR`, then returns HTTP 502.
- If `POST /draft` fails, n8n attempts to record the `drafting` stage as `failed` with error code `DRAFT_API_ERROR`, then returns HTTP 502.

The failure telemetry key includes the n8n execution ID, so a fresh workflow execution can record a new failed attempt without duplicating a prior attempt. The webhook response does not present the ticket as successful. The error code is intentionally stable and non-sensitive; inspect the corresponding n8n execution for the underlying node error. Ticket-persistence and telemetry-node failures still stop execution and must be monitored in n8n execution history. This export has not yet been imported or exercised in a live n8n instance, so validate node behavior against your n8n version before activation.
