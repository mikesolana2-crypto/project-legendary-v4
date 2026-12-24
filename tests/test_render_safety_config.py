from pathlib import Path


def test_render_blueprint_does_not_auto_deploy_or_start_provider_scheduler():
    blueprint = (Path(__file__).resolve().parents[1] / "render.yaml").read_text()
    assert 'autoDeployTrigger: "off"' in blueprint
    assert 'key: ENABLE_DAILY_RESEARCH\n        value: "false"' in blueprint
    assert "Paid compute plus persistent disk" in blueprint



def test_docker_build_context_excludes_local_data_and_credentials():
    ignore = (Path(__file__).resolve().parents[1] / ".dockerignore").read_text()
    for pattern in (".env", ".env.*", "!.env.example", "*.sqlite3",
                    "*.sqlite3-*", "*.db", "*.db-*", "*.pem", "*.key"):
        assert pattern in ignore
