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
