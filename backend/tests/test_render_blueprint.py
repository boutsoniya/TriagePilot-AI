from pathlib import Path


def test_render_blueprint_is_zero_spend_and_uses_ephemeral_sqlite():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()

    api_service = blueprint.split("name: triagepilot-api", 1)[1].split(
        "name: triagepilot-dashboard", 1
    )[0]
    assert "name: triagepilot-api" in blueprint
    assert "plan: free" in api_service
    assert "numInstances: 1" in api_service
    assert "DATABASE_PATH" in api_service
    assert "value: /tmp/triagepilot-demo.db" in api_service
    assert "mountPath:" not in api_service
    assert "disk:" not in api_service
    assert "healthCheckPath: /ready" in api_service
    assert "TRIAGEPILOT_API_TOKENS" in api_service
    assert "sync: false" in api_service


def test_render_dashboard_is_free_and_points_to_configured_api():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    dashboard_service = blueprint.split("name: triagepilot-dashboard", 1)[1]

    assert "plan: free" in dashboard_service
    assert "streamlit run dashboard/app.py" in dashboard_service
    assert "TRIAGEPILOT_API_URL" in dashboard_service
    assert "sync: false" in dashboard_service


def test_render_blueprint_does_not_create_paid_resources():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()

    assert blueprint.count("plan: free") == 2
    assert "plan: starter" not in blueprint
    assert "disk:" not in blueprint
    assert "type: pserv" not in blueprint
    assert "type: worker" not in blueprint


def test_render_blueprint_does_not_scale_sqlite_service_horizontally():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    api_service = blueprint.split("name: triagepilot-api", 1)[1].split(
        "name: triagepilot-dashboard", 1
    )[0]

    assert "numInstances: 1" in api_service
    assert "scaling:" not in api_service


def test_render_api_uses_database_aware_readiness_endpoint():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    api_service = blueprint.split("name: triagepilot-api", 1)[1].split(
        "name: triagepilot-dashboard", 1
    )[0]
    assert "healthCheckPath: /ready" in api_service
