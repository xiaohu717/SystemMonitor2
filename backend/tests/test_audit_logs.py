from datetime import timedelta
import json

from flask import g

from app.extensions import db
from app.models import AuditLog, Server
from app.services.agent_deploy import deploy_server_agent
from app.services.agent_service import mark_server_agent_heartbeat
from app.services.analysis import ingest_success_report
from app.utils import iso, utcnow
from tests.helpers import create_agent_system, file_item


def test_operation_log_records_route_location_and_redacts_password(client):
    response = client.post("/api/servers", json={
        "name": "AUDIT-SERVER-01",
        "ip_address": "10.10.1.20",
        "os_type": "windows",
        "connection_type": "ssh",
        "port": 22,
        "username": "monitor",
        "auth_type": "password",
        "password": "PlainSecret!123",
    })
    assert response.status_code == 201, response.get_json()
    request_id = response.headers.get("X-Request-ID")
    assert request_id

    listing = client.get("/api/logs", query_string={"search": "servers.create_server"})
    assert listing.status_code == 200, listing.get_json()
    items = listing.get_json()["items"]
    assert items
    log = next(item for item in items if item["action"] == "servers.create_server")
    assert log["method"] == "POST"
    assert log["status_code"] == 201
    assert log["module"] == "servers"
    assert log["request_id"] == request_id
    assert log["code_file"].endswith("backend/app/api/servers.py")
    assert log["code_function"] == "create_server"
    assert log["code_line"] and log["code_line"] > 0
    assert log["code_location"].endswith(f":{log['code_line']}")

    detail_response = client.get(f"/api/logs/{log['id']}")
    assert detail_response.status_code == 200
    detail = detail_response.get_json()["log"]
    assert detail["request_payload"] and detail["response_payload"]
    assert "PlainSecret!123" not in detail["request_payload"]
    assert '"password": "***"' in detail["request_payload"]


def test_failed_operation_records_warning_error_and_route_location(client):
    response = client.post("/api/systems", json={})
    assert response.status_code == 400
    assert response.headers.get("X-Request-ID")

    listing = client.get("/api/logs", query_string={
        "level": "warning",
        "module": "systems",
        "search": "systems.create_system",
    })
    assert listing.status_code == 200, listing.get_json()
    items = listing.get_json()["items"]
    assert items
    log = items[0]
    assert log["level"] == "warning"
    assert log["status_code"] == 400
    assert log["error_message"] == "系统名称不能为空"
    assert log["code_function"] == "create_system"
    assert log["code_file"].endswith("backend/app/api/systems.py")

def test_heartbeat_is_not_logged_and_latest_write_is_first(client, app):
    ctx = create_agent_system(client, name="AuditHeartbeatSystem")
    heartbeat = client.post("/api/agent/heartbeat", json={
        "version": "1.1.1",
        "hostname": "audit-host",
    }, headers=ctx["headers"])
    assert heartbeat.status_code == 200, heartbeat.get_json()

    assert client.get("/api/systems").status_code == 200
    with app.app_context():
        assert AuditLog.query.filter_by(action="agent.agent_heartbeat").count() == 0

    default_list = client.get("/api/logs").get_json()["items"]
    assert default_list
    assert all(item["method"] != "GET" for item in default_list)
    assert default_list[0]["action"] == "systems.create_system"

    read_list = client.get("/api/logs", query_string={"include_reads": "1"}).get_json()["items"]
    assert any(item["action"] == "systems.list_systems" for item in read_list)

def test_delete_single_log_and_clear_all_logs(client):
    created = client.post("/api/servers", json={
        "name": "AUDIT-DELETE-LOG-SERVER",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    assert created.status_code == 201
    items = client.get("/api/logs").get_json()["items"]
    assert items
    log_id = items[0]["id"]

    deleted = client.delete(f"/api/logs/{log_id}")
    assert deleted.status_code == 200, deleted.get_json()
    assert deleted.get_json()["message"] == "操作日志删除成功"
    assert client.get(f"/api/logs/{log_id}").status_code == 404

    second = client.post("/api/servers", json={
        "name": "AUDIT-CLEAR-LOG-SERVER",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    assert second.status_code == 201
    cleared = client.delete("/api/logs")
    assert cleared.status_code == 200, cleared.get_json()
    assert cleared.get_json()["message"] == "全部操作日志已清空"
    assert cleared.get_json()["count"] >= 1
    assert client.get("/api/logs").get_json()["meta"]["total"] == 0

def _create_ssh_server(client, name):
    response = client.post("/api/servers", json={
        "name": name,
        "ip_address": "10.20.11.14",
        "os_type": "windows",
        "connection_type": "ssh",
        "port": 22,
        "username": "monitor",
        "auth_type": "password",
        "password": "InstallSecret!123",
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()["server"]["id"]


def test_install_command_trace_masks_token(client, app, monkeypatch):
    server_id = _create_ssh_server(client, "INSTALL-LOG-COMMAND")
    captured = {}

    def fake_remote_command(server, command, timeout=120):
        captured["command"] = command
        return 0, "installed successfully", ""

    monkeypatch.setattr("app.services.agent_deploy.execute_remote_command", fake_remote_command)

    with app.app_context():
        server = db.session.get(Server, server_id)
        token = "smk_secret_install_token_123456"
        with app.test_request_context(f"/api/servers/{server_id}/deploy-agent", method="POST"):
            g.audit_request_id = "trace-command-test"
            result = deploy_server_agent(server, "http://192.168.1.100:5000", token, timeout=10)
            trace = list(g.audit_trace or [])
        assert result["exit_code"] == 0
        assert AuditLog.query.filter_by(module="install").count() == 0
        command_step = next(item for item in trace if item["action"] == "install.command")
        result_step = next(item for item in trace if item["action"] == "install.command_result")
        assert token not in json.dumps(trace, ensure_ascii=False)
        assert "smk_***" in command_step["message"]
        assert "http://192.168.1.100:5000" in command_step["message"]
        assert command_step["code_file"].endswith("backend/app/services/agent_deploy.py")
        assert command_step["code_function"] == "deploy_server_agent"
        assert command_step["code_line"] and command_step["code_line"] > 0
        assert result_step["response"]["exit_code"] == 0
        assert "installed successfully" in result_step["response"]["stdout"]


def test_one_click_install_is_one_log_with_complete_trace(client, app, monkeypatch):
    server_id = _create_ssh_server(client, "INSTALL-LOG-FLOW")
    created = client.post("/api/systems", json={
        "name": "INSTALL-LOG-SYSTEM",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server_id,
        "deployment_path": "/opt/install-log",
    })
    assert created.status_code == 201, created.get_json()
    rule_id = created.get_json()["system"]["rule"]["id"]
    enabled = client.put(f"/api/rules/{rule_id}", json={"enabled": True})
    assert enabled.status_code == 200, enabled.get_json()

    def fake_remote_command(server, command, timeout=120):
        mark_server_agent_heartbeat(server.agent, {"version": "1.1.1", "hostname": "install-log-host"})
        now = utcnow().replace(microsecond=0)
        for system in server.systems:
            ingest_success_report(system, {
                "status": "success",
                "started_at": iso(now - timedelta(seconds=1)),
                "completed_at": iso(now),
                "agent_version": "1.1.1",
                "files": [file_item("main.py", "print(1)")],
            }, trigger_type="agent")
        db.session.commit()
        return 0, "installed", ""

    monkeypatch.setattr("app.services.agent_deploy.execute_remote_command", fake_remote_command)

    operation_id = "install-log-operation-001"
    response = client.post(
        f"/api/servers/{server_id}/deploy-agent",
        headers={"X-Operation-ID": operation_id},
    )
    assert response.status_code == 200, response.get_json()
    request_id = response.headers.get("X-Request-ID")
    assert request_id == operation_id

    logs = client.get("/api/logs", query_string={
        "module": "install",
        "per_page": 50,
        "search": request_id,
    }).get_json()["items"]
    assert len(logs) == 1
    log = logs[0]
    assert log["request_id"] == request_id
    assert log["action"] == "install.deploy_agent"
    assert log["method"] == "POST"
    assert log["message"].startswith("一键安装完成")

    detail = client.get(f"/api/logs/{log['id']}").get_json()["log"]
    trace = detail["operation_trace"]
    actions = [item["action"] for item in trace]
    assert actions == [
        "install.start",
        "install.command",
        "install.command_result",
        "install.wait",
        "install.verify",
        "install.result",
    ]

    progress = client.get(f"/api/logs/operation/{operation_id}").get_json()["operation"]
    assert progress["status"] == "completed"
    assert [item["action"] for item in progress["steps"]] == actions
    assert all(item["code_location"] for item in trace)
    command_step = next(item for item in trace if item["action"] == "install.command")
    assert "smk_***" in command_step["message"]
    assert command_step["request"]["command"]
    assert "installed" in next(item for item in trace if item["action"] == "install.command_result")["response"]["stdout"]
    setup = client.get(f"/api/servers/{server_id}/agent-setup").get_json()["agent_setup"]
    assert setup["token"] not in json.dumps(detail, ensure_ascii=False)
    assert detail["response_payload"]
