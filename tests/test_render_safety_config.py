from pathlib import Path


def test_render_blueprint_does_not_auto_deploy_or_start_provider_scheduler():
    blueprint = (Path(__file__).resolve().parents[1] / "render.yaml").read_text()
    assert 'autoDeployTrigger: "off"' in blueprint
    assert 'key: ENABLE_DAILY_RESEARCH\n        value: "false"' in blueprint
    assert "Paid compute plus persistent disk" in blueprint
