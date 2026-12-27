from datetime import timedelta

from app.extensions import db
from app.models import MonitoredSystem, Scan, Server
from app.services.agent_service import mark_server_agent_heartbeat
from app.services.analysis import ingest_success_report
from app.services.server_agent_deploy import reinstall_server_agent
from app.utils import iso, utcnow
from tests.helpers import create_agent_system, enable_rule, file_item


def _create_second_system(client, server_id, name, language):
    response = client.post("/api/systems", json={
        "name": name,
        "owner": "Tester",
        "environment": "testing",
        "language": language,
        "server_id": server_id,
        "deployment_path": f"/opt/{name.lower()}",
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def test_server_agent_setup_shared_config_and_multi_system_scan(client, app):
    first = create_agent_system(client, name="SharedAgent-A")
    client.put(f"/api/rules/{first['rule_id']}", json={"enabled": True})
    second = _create_second_system(client, first["server_id"], "SharedAgent-B", "Java")
    client.put(f"/api/rules/{second['system']['rule']['id']}", json={"enabled": True})

    setup_before = client.get(f"/api/servers/{first['server_id']}/agent-setup").get_json()
    assert setup_before["shared_agent"] is True
    assert setup_before["systems_count"] == 2
    assert setup_before["enabled_systems_count"] == 2
    assert setup_before["can_remote_install"] is False

    updated = client.put(f"/api/servers/{first['server_id']}", json={
        "os_type": "windows",
        "connection_type": "ssh",
        "port": 22,
        "username": "xiaohu",
        "auth_type": "password",
        "password": "TestPassword!123",
    })
    assert updated.status_code == 200, updated.get_json()
    setup_after = client.get(f"/api/servers/{first['server_id']}/agent-setup").get_json()
    assert setup_after["can_remote_install"] is True
    token = setup_after["agent_setup"]["token"]
    headers = {"X-Agent-Token": token}

    heartbeat = client.post("/api/agent/heartbeat", json={"version": "1.1.0", "hostname": "shared-host"}, headers=headers)
    assert heartbeat.status_code == 200, heartbeat.get_json()

    config = client.get("/api/agent/config", headers=headers)
    assert config.status_code == 200, config.get_json()
    config_data = config.get_json()
    assert config_data["agent_scope"] == "server"
    assert len(config_data["systems"]) == 2
    by_name = {item["system_name"]: item for item in config_data["systems"]}
    assert "*.py" in by_name["SharedAgent-A"]["rule"]["include"]
    assert "*.jar" in by_name["SharedAgent-B"]["rule"]["include"]

    for expected_name, expected_path in (("SharedAgent-A", "a.py"), ("SharedAgent-B", "b.jar")):
        system_config = by_name[expected_name]
        report = {
            "system_id": system_config["system_id"],
            "status": "success",
            "started_at": iso(utcnow() - timedelta(seconds=1)),
            "completed_at": iso(utcnow()),
            "agent_version": "1.1.0",
            "hostname": "shared-host",
            "files": [file_item(expected_path, expected_name)],
        }
        response = client.post("/api/agent/scan", json=report, headers=headers)
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["system_id"] == system_config["system_id"]

    first_detail = client.get(f"/api/systems/{first['system_id']}").get_json()["system"]
    second_detail = client.get(f"/api/systems/{second['system']['id']}").get_json()["system"]
    assert first_detail["agent"]["installed"] is True
    assert first_detail["agent"]["online"] is True
    assert second_detail["agent"]["installed"] is True
    assert second_detail["agent"]["online"] is True
    assert first_detail["recent_scans"][0]["file_count"] == 1
    assert second_detail["recent_scans"][0]["file_count"] == 1

    # A server token must not access a system belonging to another server.
    other = create_agent_system(client, name="OtherServerSystem")
    unauthorized = client.post("/api/agent/scan", json={
        "system_id": other["system_id"],
        "status": "success",
        "files": [],
    }, headers=headers)
    assert unauthorized.status_code == 403


def test_server_reinstall_resets_all_systems_and_verifies_each_scan(client, app, monkeypatch):
    first = create_agent_system(client, name="Reinstall-A")
    client.put(f"/api/rules/{first['rule_id']}", json={"enabled": True})
    second = _create_second_system(client, first["server_id"], "Reinstall-B", "Java")
    client.put(f"/api/rules/{second['system']['rule']['id']}", json={"enabled": True})

    with app.app_context():
        server = db.session.get(Server, first["server_id"])
        for system in server.systems:
            ingest_success_report(system, {
                "status": "success",
                "started_at": iso(utcnow() - timedelta(seconds=1)),
                "completed_at": iso(utcnow()),
                "agent_version": "1.0.0",
                "files": [file_item("old.txt", f"old-{system.name}")],
            }, trigger_type="system")
        db.session.commit()
        assert Scan.query.filter(Scan.system_id.in_([first["system_id"], second["system"]["id"]])).count() == 2

    def fake_deploy(server, base_url, token, timeout=120):
        mark_server_agent_heartbeat(server.agent, {"version": "1.1.0", "hostname": "reinstall-host"})
        for system in server.systems:
            ingest_success_report(system, {
                "status": "success",
                "started_at": iso(utcnow() - timedelta(seconds=1)),
                "completed_at": iso(utcnow()),
                "agent_version": "1.1.0",
                "files": [file_item(f"{system.name}.py", "new-baseline")],
            }, trigger_type="agent")
        db.session.commit()
        return {"exit_code": 0, "output": "installed", "error": ""}

    monkeypatch.setattr("app.services.server_agent_deploy.deploy_server_agent", fake_deploy)
    with app.app_context():
        server = db.session.get(Server, first["server_id"])
        result = reinstall_server_agent(server, "http://127.0.0.1:5000")
        assert result["reset"]["performed"] is True
        assert result["reset"]["counts"]["scans"] == 2
        assert result["reset"]["token_rotated"] is True
        assert len(result["verification"]["systems"]) == 2
        assert all(item["scan_received"] for item in result["verification"]["systems"])
        for item in result["verification"]["systems"]:
            assert item["file_count"] == 1

    with app.app_context():
        system_ids = [first["system_id"], second["system"]["id"]]
        scans = Scan.query.filter(Scan.system_id.in_(system_ids)).order_by(Scan.id.asc()).all()
        assert len(scans) == 2
        assert all(scan.is_baseline for scan in scans)
        assert all(scan.file_count == 1 for scan in scans)