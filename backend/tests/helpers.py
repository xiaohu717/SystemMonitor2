import hashlib
from datetime import timedelta

from app.extensions import db
from app.models import ChangeSession, MonitoredSystem, Server
from app.utils import utcnow


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def iso(moment):
    return moment.isoformat().replace("+00:00", "Z")


def file_item(path, content):
    return {
        "name": path.rsplit("/", 1)[-1],
        "relative_path": path,
        "size": len(content.encode("utf-8")),
        "modified_at": "2026-12-22T08:00:00Z",
        "sha256": sha(content),
    }


def create_agent_system(client, name="DemoSystem", path="/opt/demo"):
    server_response = client.post("/api/servers", json={
        "name": f"{name}-server",
        "ip_address": "10.0.0.11",
        "os_type": "linux",
        "connection_type": "agent",
        "description": "test server",
    })
    assert server_response.status_code == 201, server_response.get_json()
    server_id = server_response.get_json()["server"]["id"]
    system_response = client.post("/api/systems", json={
        "name": name,
        "owner": "测试负责人",
        "environment": "production",
        "language": "Python",
        "server_id": server_id,
        "deployment_path": path,
    })
    assert system_response.status_code == 201, system_response.get_json()
    data = system_response.get_json()
    return {
        "server_id": server_id,
        "system_id": data["system"]["id"],
        "rule_id": data["system"]["rule"]["id"],
        "token": data["agent_setup"]["token"],
        "headers": {"X-Agent-Token": data["agent_setup"]["token"]},
    }


def enable_rule(client, rule_id, **overrides):
    payload = {
        "enabled": True,
        "include_patterns": ["*.py", "*.dll", "*.json"],
        "exclude_patterns": ["logs/**", "temp/**"],
        "interval_seconds": 60,
        "stable_checks": 3,
        "session_window_minutes": 30,
    }
    payload.update(overrides)
    response = client.put(f"/api/rules/{rule_id}", json=payload)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def post_scan(client, ctx, files, completed_at, status="success", error=None, version="1.0.0", scope_version=None):
    payload = {
        "status": status,
        "started_at": iso(completed_at - timedelta(seconds=3)),
        "completed_at": iso(completed_at),
        "agent_version": version,
        "hostname": "agent-host",
        "files": files if status == "success" else [],
    }
    if error:
        payload["error"] = error
    if scope_version:
        payload["scope_version"] = scope_version
    return client.post("/api/agent/scan", json=payload, headers=ctx["headers"])