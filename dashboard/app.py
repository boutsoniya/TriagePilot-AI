"""Streamlit operator console for the TriagePilot human review API.

Set TRIAGEPILOT_API_URL to the FastAPI base URL before launching.
This demo UI records reviewer decisions; it never sends customer messages.
"""
import os

import requests
import streamlit as st

API_URL = os.getenv("TRIAGEPILOT_API_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT_SECONDS = 15

st.set_page_config(page_title="TriagePilot | Review Desk", page_icon="🧭", layout="wide")
st.title("TriagePilot — Review Desk")
st.caption("Inspect evidence-backed drafts. Human decisions stay in control.")
st.info("Operator actions require a configured bearer token. Outbound delivery remains simulated.")


def auth_headers():
    token = st.session_state.get("api_token", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def api_get(path: str):
    response = requests.get(f"{API_URL}{path}", headers=auth_headers(), timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def api_post(path: str, payload: dict):
    response = requests.post(
        f"{API_URL}{path}", json=payload, headers=auth_headers(), timeout=TIMEOUT_SECONDS
    )
    response.raise_for_status()
    return response.json()


with st.sidebar:
    st.subheader("Connection")
    st.code(API_URL)
    st.text_input("Operator API token", type="password", key="api_token")
    if st.button("Check API readiness", use_container_width=True):
        try:
            readiness = api_get("/ready")
            st.success(f"API: {readiness['status']} · database: {readiness['database']}")
        except requests.RequestException as exc:
            st.error(f"API unavailable: {exc}")

if not st.session_state.get("api_token", "").strip():
    st.info("Enter your operator API token in the sidebar to access the review desk.")
    st.stop()

try:
    current_operator = api_get("/auth/me")
except requests.RequestException as exc:
    st.error(f"Authentication failed or API unavailable: {exc}")
    st.stop()
st.caption(f"Signed in as **{current_operator['subject']}** · role: **{current_operator['role']}**")

st.subheader("Operations snapshot")
try:
    metrics = api_get("/metrics/summary")
    m1, m2, m3, m4, m5, m6, m7 = st.columns(7)
    m1.metric("Tickets received", metrics["tickets_total"])
    m2.metric("Pending reviews", metrics["pending_reviews"])
    m3.metric("Approval rate", f'{metrics["approval_rate"]:.0%}')
    m4.metric("Escalations", metrics["reviews_by_status"].get("escalate", 0))
    m5.metric("Resolution rate", "{}%".format(round(metrics["resolution_rate"] * 100)))
    m6.metric("Replies queued", metrics["queued_outbound"])
    m7.metric("Simulated deliveries", metrics["simulated_deliveries"])
    st.caption(
        f'{metrics["decided_reviews"]} of {metrics["reviews_total"]} review items decided · '
        f'Edit rate {metrics["edit_rate"]:.0%} · Rejection rate {metrics["rejection_rate"]:.0%}'
    )
except requests.RequestException as exc:
    st.info(f"Metrics are temporarily unavailable: {exc}")


st.divider()
st.subheader("Record a confirmed customer outcome")
st.caption("Only mark resolved after the support team confirms the issue is fixed. Review approval alone does not count as resolution.")
with st.form("ticket_resolution_form"):
    resolution_ticket_id = st.text_input("Ticket UUID")
    resolution_note = st.text_area("Outcome evidence / customer confirmation")
    resolution_value = st.radio("Current outcome", options=["Resolved", "Still open"], horizontal=True)
    submitted = st.form_submit_button("Save ticket outcome")
    if submitted:
        if not resolution_ticket_id.strip() or not resolution_note.strip():
            st.error("Ticket UUID and outcome note are required.")
        else:
            try:
                outcome = api_post(f"/tickets/{resolution_ticket_id.strip()}/resolution", {"resolved": resolution_value == "Resolved", "resolved_by": current_operator["subject"], "note": resolution_note.strip()})
                st.success("Ticket outcome recorded as {}.".format(outcome["resolution_status"]))
                st.rerun()
            except requests.HTTPError as exc:
                detail = exc.response.text if exc.response is not None else str(exc)
                st.error("Could not save outcome: {}".format(detail))
            except requests.RequestException as exc:
                st.error("API request failed: {}".format(exc))


st.divider()
st.subheader("Approved replies — simulated outbox")
st.caption(
    "Only explicitly approved replies appear here. Marking one delivered records a demo event; "
    "it does not send a real email or message."
)
try:
    outbox = api_get("/outbox")
    if not outbox["items"]:
        st.info("No approved replies are waiting in the outbox.")
    for item in outbox["items"]:
        with st.expander(
            f'{item["customer_id"]} · {item["ticket_id"]} · {item["status"]}'
        ):
            st.text_area(
                "Approved message",
                value=item["message"],
                key=f'outbox-message-{item["outbox_id"]}',
                disabled=True,
            )
            delivered_by = current_operator["subject"]
            if st.button(
                "Record simulated delivery",
                key=f'outbox-deliver-{item["outbox_id"]}',
            ):
                try:
                    result = api_post(
                        f'/outbox/{item["outbox_id"]}/simulate-delivery',
                        {"delivered_by": delivered_by,
                         "note": "Recorded from the TriagePilot demo dashboard"},
                    )
                    st.success(
                        f'Simulated delivery recorded at {result["delivered_at"]}.'
                    )
                    st.rerun()
                except requests.RequestException as exc:
                    st.error(f"Could not record simulated delivery: {exc}")
except requests.RequestException as exc:
    st.warning(f"Outbox is temporarily unavailable: {exc}")

st.divider()
st.subheader("Workflow execution monitor")
st.caption("Look up an execution using the workflow_execution_id returned by POST /tickets.")
workflow_id = st.text_input("Workflow execution ID", key="workflow_execution_lookup")
if st.button("Inspect workflow", disabled=not workflow_id.strip()):
    try:
        workflow = api_get(f"/workflows/{workflow_id.strip()}")
        st.session_state["inspected_workflow"] = workflow
    except requests.HTTPError as exc:
        st.error(f"Workflow not found or access denied: {exc.response.text}")
    except requests.RequestException as exc:
        st.error(f"Could not load workflow: {exc}")
if st.session_state.get("inspected_workflow"):
    workflow = st.session_state["inspected_workflow"]
    st.write(
        f"**Status:** {workflow['status']} · **Current stage:** {workflow['current_stage']} · "
        f"**Retries:** {workflow['retry_count']}"
    )
    if workflow.get("error_code"):
        st.warning(f"Last error code: {workflow['error_code']}")
    st.dataframe(workflow["events"], use_container_width=True, hide_index=True)
try:
    workflow_metrics = api_get("/metrics/workflows")
    st.caption(f"Workflow counts: {workflow_metrics['executions_by_status'] or 'No executions yet'}")
    if workflow_metrics["failures_by_stage"]:
        st.dataframe(workflow_metrics["failures_by_stage"], use_container_width=True, hide_index=True)
except requests.RequestException as exc:
    st.info(f"Workflow metrics are unavailable: {exc}")

st.subheader("Pending reviews")
try:
    queue = api_get("/reviews?status_filter=pending")["items"]
except requests.RequestException as exc:
    st.error(f"Could not load the review queue: {exc}")
    st.info("Start the FastAPI backend and verify TRIAGEPILOT_API_URL.")
    st.stop()

if not queue:
    st.success("No pending reviews. New drafts will appear here.")
    st.stop()

st.caption(f"{len(queue)} item(s) waiting for a decision.")
labels = {
    item["review_id"]: f"{item['subject']} · {item['customer_id']}"
    for item in queue
}
selected_id = st.selectbox(
    "Select a ticket",
    options=list(labels),
    format_func=lambda review_id: labels[review_id],
)
selected = next(item for item in queue if item["review_id"] == selected_id)

left, right = st.columns([1, 1], gap="large")
with left:
    st.markdown("#### Ticket")
    st.write(f"**Subject:** {selected['subject']}")
    st.write(f"**Customer:** {selected['customer_id']}")
    st.write(f"**Ticket ID:** `{selected['ticket_id']}`")
    st.markdown("#### Evidence")
    for index, citation in enumerate(selected["citations"], start=1):
        with st.expander(
            f"{index}. {citation['title']} · score {citation['score']:.2f}",
            expanded=True,
        ):
            st.write(f"**Source:** {citation['source']}")
            st.write(f"**Chunk:** `{citation['chunk_id']}`")

with right:
    st.markdown("#### Proposed response")
    if selected["draft"]:
        st.text_area(
            "Draft (read-only preview)",
            value=selected["draft"],
            height=300,
            disabled=True,
            label_visibility="collapsed",
        )
    else:
        st.warning("No automated draft was created for this ticket.")
        st.info(selected.get("review_reason") or "Human assessment is required.")

st.divider()
st.markdown("#### Record your decision")
reviewer = current_operator["subject"]
st.caption(f"Reviewer identity is verified by the API: {reviewer}")
note = st.text_input("Review note (optional)")
edited = st.text_area("Edited response (required only when choosing Edit)", height=130)

c1, c2, c3, c4 = st.columns(4)
actions = [
    (c1, "Approve", "approve", None),
    (c2, "Save edit", "edit", edited),
    (c3, "Reject", "reject", None),
    (c4, "Escalate", "escalate", None),
]
for column, label, decision, edited_response in actions:
    with column:
        disabled = decision == "approve" and not selected["draft"]
        if st.button(label, use_container_width=True, disabled=disabled, type="primary" if decision == "approve" else "secondary"):
            if not reviewer.strip():
                st.error("Enter a reviewer identifier before recording a decision.")
            elif decision == "edit" and not edited.strip():
                st.error("Enter the revised response before saving an edit.")
            else:
                payload = {
                    "decision": decision,
                    "reviewer": reviewer.strip(),
                    "note": note.strip() or None,
                }
                if decision == "edit":
                    payload["edited_response"] = edited.strip()
                try:
                    result = api_post(
                        f"/reviews/{selected_id}/decision", payload
                    )
                    st.success(
                        f"Decision recorded: {result['decision']} "
                        f"by {result['reviewer']}."
                    )
                    st.rerun()
                except requests.HTTPError as exc:
                    detail = exc.response.text if exc.response is not None else str(exc)
                    st.error(f"Could not record decision: {detail}")
                except requests.RequestException as exc:
                    st.error(f"API request failed: {exc}")

st.caption("Every decision is persisted with reviewer, timestamp, and optional note.")
