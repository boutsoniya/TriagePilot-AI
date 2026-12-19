import json
from pathlib import Path


WORKFLOW_PATH = (
    Path(__file__).resolve().parents[2]
    / "workflows"
    / "triagepilot-ticket-intake.json"
)


def load_workflow():
    return json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))


def test_exported_workflow_is_inactive_and_has_unique_node_ids():
    workflow = load_workflow()
    node_ids = [node["id"] for node in workflow["nodes"]]

    assert workflow["active"] is False
    assert len(node_ids) == len(set(node_ids))


def test_triage_and_drafting_errors_route_to_failure_telemetry():
    workflow = load_workflow()
    nodes = {node["name"]: node for node in workflow["nodes"]}
    connections = workflow["connections"]

    expected = [
        (
            "Classify and Prioritize",
            "Record Triage Failure",
            "Return Triage Failure",
            "triage",
            "TRIAGE_API_ERROR",
        ),
        (
            "Create Evidence-Grounded Draft",
            "Record Drafting Failure",
            "Return Drafting Failure",
            "drafting",
            "DRAFT_API_ERROR",
        ),
    ]

    for source, failure_node, response_node, stage, error_code in expected:
        assert nodes[source]["onError"] == "continueErrorOutput"
        outputs = connections[source]["main"]
        assert len(outputs) == 2
        assert outputs[1][0]["node"] == failure_node
        assert connections[failure_node]["main"][0][0]["node"] == response_node

        failure = nodes[failure_node]
        assert f"stage: '{stage}'" in failure["parameters"]["body"]
        assert "status: 'failed'" in failure["parameters"]["body"]
        assert f"error_code: '{error_code}'" in failure["parameters"]["body"]
        headers = failure["parameters"]["headerParameters"]["parameters"]
        assert any(header["name"] == "Idempotency-Key" for header in headers)

        response = nodes[response_node]
        assert response["parameters"]["options"]["responseCode"] == 502


def test_failure_telemetry_does_not_replace_success_path():
    workflow = load_workflow()
    connections = workflow["connections"]

    assert connections["Classify and Prioritize"]["main"][0][0]["node"] == "Complete Triage Trace"
    assert connections["Create Evidence-Grounded Draft"]["main"][0][0]["node"] == "Complete Drafting Trace"



def test_stage_idempotency_keys_are_unique_per_n8n_execution():
    workflow = load_workflow()
    stage_nodes = [
        node
        for node in workflow["nodes"]
        if node.get("parameters", {}).get("url", "").find("/stages") != -1
    ]

    assert stage_nodes
    for node in stage_nodes:
        headers = node["parameters"]["headerParameters"]["parameters"]
        key = next(
            header["value"]
            for header in headers
            if header["name"] == "Idempotency-Key"
        )
        assert "$execution.id" in key, node["name"]

    intake = next(
        node for node in workflow["nodes"] if node["name"] == "Persist Ticket"
    )
    intake_headers = intake["parameters"]["headerParameters"]["parameters"]
    intake_key = next(
        header["value"]
        for header in intake_headers
        if header["name"] == "Idempotency-Key"
    )
    assert "$execution.id" not in intake_key


def test_internal_triage_node_uses_integration_bearer_token():
    workflow = load_workflow()
    node = next(node for node in workflow["nodes"] if node["name"] == "Classify and Prioritize")
    assert node["parameters"]["sendHeaders"] is True
    headers = node["parameters"]["headerParameters"]["parameters"]
    authorization = next(header for header in headers if header["name"] == "Authorization")
    assert "$env.TRIAGEPILOT_API_TOKEN" in authorization["value"]


def test_every_internal_http_request_uses_the_configured_integration_token():
    workflow = load_workflow()
    http_nodes = [
        node for node in workflow["nodes"]
        if node.get("type") == "n8n-nodes-base.httpRequest"
    ]

    assert http_nodes
    for node in http_nodes:
        parameters = node["parameters"]
        headers = parameters.get("headerParameters", {}).get("parameters", [])
        authorization = [
            header for header in headers
            if header.get("name", "").lower() == "authorization"
        ]
        assert len(authorization) == 1, node["name"]
        assert "$env.TRIAGEPILOT_API_TOKEN" in authorization[0]["value"], node["name"]
        assert "$env.TRIAGEPILOT_API_URL" in parameters["url"], node["name"]


def test_workflow_export_contains_no_literal_bearer_or_provider_secrets():
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "replace-with-real-token" not in workflow_text
    assert "AIza" not in workflow_text
    assert "sk_live_" not in workflow_text
    assert "TRIAGEPILOT_API_TOKEN" in workflow_text
