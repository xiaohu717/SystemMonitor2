from datetime import timedelta

from app.extensions import db
from app.models import MonitoredSystem, Scan
from app.services.agent_deploy import deploy_agent_to_server
from app.services.agent_service import mark_agent_heartbeat
from app.services.analysis import ingest_success_report
from app.utils import utcnow
from tests.helpers import file_item, iso


def test_local_server_simple_mode_connection_and_path_validation(client, app, tmp_path):
    server_response = client.post("/api/servers", json={
        "name": "LOCAL-SIMPLE",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
        "description": "local windows test",
    })
    assert server_response.status_code == 201, server_response.get_json()
    server = server_response.get_json()["server"]
    assert server["connection_type"] == "local"
    assert server["has_credentials"] is False
    assert server["port"] is None
    assert server["username"] is None
    assert "本机模式" in server["credential_hint"]

    test_response = client.post(f"/api/servers/{server['id']}/test")
    assert test_response.status_code == 200, test_response.get_json()
    assert test_response.get_json()["result"]["success"] is True
    assert test_response.get_json()["server"]["status"] == "local_online"

    system_response = client.post("/api/systems", json={
        "name": "LocalSimpleSystem",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server["id"],
        "deployment_path": str(tmp_path),
    })
    assert system_response.status_code == 201, system_response.get_json()
    system_id = system_response.get_json()["system"]["id"]

    validated = client.post(f"/api/systems/{system_id}/validate-path")
    assert validated.status_code == 200, validated.get_json()
    assert validated.get_json()["system"]["path_valid"] is True

    setup = client.get(f"/api/systems/{system_id}/agent-setup").get_json()
    assert setup["can_remote_install"] is True
    assert setup["connection_type"] == "local"
    assert setup["server_ip"] == "127.0.0.1"


def test_local_deploy_branch_calls_local_installer(client, app, tmp_path, monkeypatch):
    server_response = client.post("/api/servers", json={
        "name": "LOCAL-DEPLOY",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    server_id = server_response.get_json()["server"]["id"]
    system_response = client.post("/api/systems", json={
        "name": "LocalDeploySystem",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server_id,
        "deployment_path": str(tmp_path),
    })
    system_id = system_response.get_json()["system"]["id"]
    captured = {}

    def fake_local_install(server, base_url, token, timeout=120):
        captured.update({"server_id": server.id, "base_url": base_url, "timeout": timeout, "token_present": bool(token)})
        return 0, "local installed", ""

    monkeypatch.setattr("app.services.agent_deploy._execute_local_install", fake_local_install)
    with app.app_context():
        system = db.session.get(MonitoredSystem, system_id)
        result = deploy_agent_to_server(system, "http://127.0.0.1:5000")
    assert result["exit_code"] == 0
    assert captured == {"server_id": server_id, "base_url": "http://127.0.0.1:5000", "timeout": 120, "token_present": True}


def test_validate_input_path_before_saving_system(client, app, tmp_path):
    server_response = client.post("/api/servers", json={
        "name": "LOCAL-PATH-INPUT",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    assert server_response.status_code == 201, server_response.get_json()
    server_id = server_response.get_json()["server"]["id"]

    validated = client.post("/api/systems/validate-path", json={
        "server_id": server_id,
        "deployment_path": str(tmp_path),
    })
    assert validated.status_code == 200, validated.get_json()
    assert validated.get_json()["path_valid"] is True
    assert validated.get_json()["server_id"] == server_id
    with app.app_context():
        assert MonitoredSystem.query.count() == 0

    missing_path = tmp_path / "missing"
    missing = client.post("/api/systems/validate-path", json={
        "server_id": server_id,
        "deployment_path": str(missing_path),
    })
    assert missing.status_code == 404
    assert "不存在" in missing.get_json()["message"]


def test_saved_system_keeps_validated_path_state(client, app, tmp_path):
    server_response = client.post("/api/servers", json={
        "name": "LOCAL-PATH-SAVE",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    server_id = server_response.get_json()["server"]["id"]
    path = str(tmp_path)

    created = client.post("/api/systems", json={
        "name": "LocalPathSaved",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server_id,
        "deployment_path": path,
        "path_validation": {"valid": True, "server_id": server_id, "path": path},
    })
    assert created.status_code == 201, created.get_json()
    assert created.get_json()["system"]["path_valid"] is True

    system_id = created.get_json()["system"]["id"]
    updated_path = tmp_path / "updated"
    updated_path.mkdir()
    updated = client.put(f"/api/systems/{system_id}", json={
        "server_id": server_id,
        "deployment_path": str(updated_path),
        "path_validation": {"valid": True, "server_id": server_id, "path": str(updated_path)},
    })
    assert updated.status_code == 200, updated.get_json()
    assert updated.get_json()["system"]["path_valid"] is True
    assert updated.get_json()["system"]["deployment_path"] == str(updated_path)

