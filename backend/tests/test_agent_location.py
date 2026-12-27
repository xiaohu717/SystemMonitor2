import importlib.util
from pathlib import Path

from tests.helpers import create_agent_system


def test_system_detail_contains_default_agent_location(client):
    server = client.post("/api/servers", json={
        "name": "LOCATION-DEFAULT-SERVER",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    }).get_json()["server"]
    created = client.post("/api/systems", json={
        "name": "LOCATION-DEFAULT-SYSTEM",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server["id"],
        "deployment_path": str(Path.cwd()),
    }).get_json()["system"]
    detail = client.get(f"/api/systems/{created['id']}").get_json()["system"]
    agent = detail["agent"]
    assert agent["install_dir"]
    assert agent["agent_path"].endswith("systemmonitor_agent.py")
    assert agent["config_path"].endswith("config.json")
    assert agent["log_path"].endswith("agent.log")
    assert agent["source_path"].endswith("systemmonitor_agent.py")
    assert agent["location_reported"] is False


def test_heartbeat_reports_actual_install_paths(client):
    ctx = create_agent_system(client, name="LocationHeartbeatSystem")
    install_dir = r"C:\ProgramData\SystemMonitor"
    agent_path = install_dir + r"\systemmonitor_agent.py"
    config_path = install_dir + r"\config.json"
    setup = client.get(f"/api/servers/{ctx['server_id']}/agent-setup").get_json()["agent_setup"]
    assert setup["config_path"].endswith("config.json")
    heartbeat = client.post("/api/agent/heartbeat", json={
        "version": "1.1.1",
        "hostname": "location-host",
        "install_dir": install_dir,
        "agent_path": agent_path,
        "config_path": config_path,
    }, headers={"X-Agent-Token": setup["token"]})
    assert heartbeat.status_code == 200, heartbeat.get_json()
    detail = client.get(f"/api/systems/{ctx['system_id']}").get_json()["system"]
    agent = detail["agent"]
    assert agent["install_dir"] == install_dir
    assert agent["agent_path"] == agent_path
    assert agent["config_path"] == config_path
    assert agent["location_reported"] is True


def test_agent_client_heartbeat_sends_local_paths():
    script = Path(__file__).resolve().parents[2] / "agent" / "systemmonitor_agent.py"
    spec = importlib.util.spec_from_file_location("agent_location_test", script)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    captured = {}

    class FakeClient:
        def request_json(self, path, method="GET", payload=None):
            captured.update({"path": path, "method": method, "payload": payload})
            return {"update_available": False}

    config_path = script.parent / "config.json"
    module.heartbeat(FakeClient(), config_path=str(config_path))
    payload = captured["payload"]
    assert payload["install_dir"] == str(script.resolve().parent)
    assert payload["agent_path"] == str(script.resolve())
    assert payload["config_path"] == str(config_path.resolve())
