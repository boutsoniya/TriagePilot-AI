from pathlib import Path


def test_render_blueprint_keeps_sqlite_on_single_persistent_disk():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()

    assert "name: triagepilot-api" in blueprint
    assert "numInstances: 1" in blueprint
    assert "mountPath: /var/data" in blueprint
    assert "DATABASE_PATH" in blueprint
    assert "value: /var/data/triagepilot.db" in blueprint
    assert "healthCheckPath: /ready" in blueprint
    assert "TRIAGEPILOT_API_TOKENS" in blueprint
    assert "sync: false" in blueprint


def test_render_dashboard_is_separate_and_points_to_configured_api():
    blueprint = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()

    assert "name: triagepilot-dashboard" in blueprint
    assert "streamlit run dashboard/app.py" in blueprint
    assert "TRIAGEPILOT_API_URL" in blueprint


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
