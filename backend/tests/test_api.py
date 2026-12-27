from datetime import timedelta

from app.extensions import db
from app.models import Alert, ChangeSession, MonitoredSystem, Notification, Server
from app.utils import utcnow
from tests.helpers import create_agent_system, enable_rule, file_item, iso, post_scan, sha


def test_health_and_server_credential_is_encrypted(client, app):
    assert client.get("/api/health").status_code == 200
    response = client.post("/api/servers", json={
        "name": "WIN-SSH-01",
        "ip_address": "10.10.1.10",
        "os_type": "windows",
        "connection_type": "ssh",
        "port": 22,
        "username": "monitor",
        "auth_type": "password",
        "password": "PlainSecret!123",
        "description": "核心 Windows 服务器",
    })
    assert response.status_code == 201, response.get_json()
    payload = response.get_json()
    assert payload["server"]["has_credentials"] is True
    assert "PlainSecret!123" not in response.get_data(as_text=True)
    assert payload["server"]["credential_hint"] == "密码已加密保存"

    server_id = payload["server"]["id"]
    with app.app_context():
        server = db.session.get(Server, server_id)
        assert server.credential_ciphertext
        assert "PlainSecret!123" not in server.credential_ciphertext
        original_ciphertext = server.credential_ciphertext

    updated = client.put(f"/api/servers/{server_id}", json={
        "name": "WIN-SSH-01-更新",
        "password": "",
    })
    assert updated.status_code == 200, updated.get_json()
    with app.app_context():
        server = db.session.get(Server, server_id)
        assert server.credential_ciphertext == original_ciphertext
        assert server.name == "WIN-SSH-01-更新"

    ctx = create_agent_system(client, name="BoundSystem")
    blocked = client.delete(f"/api/servers/{ctx['server_id']}")
    assert blocked.status_code == 409
    assert "关联 1 个业务系统" in blocked.get_json()["message"]


def test_detection_session_approval_and_stabilization(client, app):
    ctx = create_agent_system(client)
    enable_rule(client, ctx["rule_id"], stable_checks=3)
    base_time = utcnow().replace(microsecond=0) - timedelta(hours=1)

    baseline_files = [
        file_item("app/main.py", "print('v1')"),
        file_item("config/app.json", '{"version": 1}'),
    ]
    response = post_scan(client, ctx, baseline_files, base_time)
    assert response.status_code == 200, response.get_json()
    baseline = response.get_json()["scan"]
    assert baseline["is_baseline"] is True
    assert baseline["file_count"] == 2
    assert len(baseline["fingerprint"]) == 64

    changed_files = [
        file_item("app/main.py", "print('v2')"),
        file_item("app/new.py", "print('new')"),
    ]
    change_time = base_time + timedelta(minutes=5)
    response = post_scan(client, ctx, changed_files, change_time)
    assert response.status_code == 200, response.get_json()
    data = response.get_json()
    assert data["scan"]["fingerprint"] != baseline["fingerprint"]
    assert data["scan"]["modified_count"] == 1
    assert data["scan"]["added_count"] == 1
    assert data["scan"]["deleted_count"] == 1
    assert data["session"]["authorization_status"] == "unauthorized"
    session_id = data["session"]["id"]

    with app.app_context():
        session = db.session.get(ChangeSession, session_id)
        assert session is not None
        assert session.change_count == 3
        alert = Alert.query.filter_by(session_id=session_id, alert_type="unauthorized_change").first()
        assert alert is not None
        assert alert.status == "open"
        assert Notification.query.filter_by(alert_id=alert.id).count() == 2
        assert {n.status for n in alert.notifications} == {"skipped"}

    detail = client.get(f"/api/change-sessions/{session_id}").get_json()["session"]
    assert len(detail["events"]) == 3
    event_map = {item["relative_path"]: item for item in detail["events"]}
    assert event_map["app/main.py"]["before_sha256"] == sha("print('v1')")
    assert event_map["app/main.py"]["after_sha256"] == sha("print('v2')")
    assert event_map["config/app.json"]["change_type"] == "deleted"
    assert event_map["app/new.py"]["change_type"] == "added"

    approval_response = client.post("/api/approvals", json={
        "system_id": ctx["system_id"],
        "title": "版本发布",
        "ticket_no": "CHG-001",
        "approved_by": "审批人",
        "starts_at": iso(change_time - timedelta(minutes=1)),
        "expires_at": iso(change_time + timedelta(hours=1)),
        "expected_changes": [
            {
                "path": "app/main.py",
                "change_type": "modified",
                "before_sha256": sha("print('v1')"),
                "after_sha256": sha("print('v2')"),
            },
            {"path": "config/app.json", "change_type": "deleted", "before_sha256": sha('{"version": 1}')},
            {"path": "app/new.py", "change_type": "added", "after_sha256": sha("print('new')")},
        ],
    })
    assert approval_response.status_code == 201, approval_response.get_json()
    assert approval_response.get_json()["reassessed_sessions"] == 1
    detail = client.get(f"/api/change-sessions/{session_id}").get_json()["session"]
    assert detail["authorization_status"] == "authorized"
    assert {item["authorization_status"] for item in detail["events"]} == {"authorized"}
    with app.app_context():
        assert Alert.query.filter_by(session_id=session_id, alert_type="unauthorized_change").first().status == "resolved"

    # Approval matches exact target Hash, so a different Hash becomes unauthorized in a new scan.
    mismatch_files = [
        file_item("app/main.py", "print('unapproved-v3')"),
        file_item("app/new.py", "print('new')"),
    ]
    mismatch_time = base_time + timedelta(minutes=10)
    mismatch = post_scan(client, ctx, mismatch_files, mismatch_time).get_json()
    assert mismatch["session"]["authorization_status"] == "unauthorized"

    # Three unchanged scans stabilize the session.
    unchanged_times = [mismatch_time + timedelta(minutes=index) for index in (1, 2, 3)]
    for index, moment in enumerate(unchanged_times):
        response = post_scan(client, ctx, mismatch_files, moment)
        assert response.status_code == 200
        session_state = response.get_json()["session"]
        assert session_state["stable_run_count"] == index + 1
        expected_status = "stable" if index == 2 else "stabilizing"
        assert session_state["status"] == expected_status

    sessions = client.get("/api/change-sessions", query_string={"system_id": ctx["system_id"]}).get_json()
    assert sessions["meta"]["total"] == 1
    assert sessions["items"][0]["status"] == "stable"


def test_path_level_approval_auto_uses_system_detection_path(client, app):
    ctx = create_agent_system(client, name="PathApprovalSystem")
    enable_rule(client, ctx["rule_id"], stable_checks=2)
    base_time = utcnow().replace(microsecond=0) - timedelta(hours=1)
    assert post_scan(client, ctx, [file_item("app.py", "v1")], base_time).status_code == 200

    change_time = base_time + timedelta(minutes=5)
    changed = post_scan(client, ctx, [file_item("app.py", "v2")], change_time).get_json()
    session_id = changed["session"]["id"]
    assert changed["session"]["authorization_status"] == "unauthorized"

    approval_response = client.post("/api/approvals", json={
        "system_id": ctx["system_id"],
        "title": "按检测路径授权发布",
        "ticket_no": "CHG-PATH-001",
        "approved_by": "审批人",
        "starts_at": iso(change_time - timedelta(minutes=1)),
        "expires_at": iso(change_time + timedelta(hours=1)),
    })
    assert approval_response.status_code == 201, approval_response.get_json()
    payload = approval_response.get_json()
    approval = payload["approval"]
    assert approval["deployment_path"] == "/opt/demo"
    assert approval["expected_changes"] == []
    assert payload["reassessed_sessions"] == 1

    session = client.get(f"/api/change-sessions/{session_id}").get_json()["session"]
    assert session["authorization_status"] == "authorized"
    assert {item["authorization_status"] for item in session["events"]} == {"authorized"}
    assert {item["approved_change_id"] for item in session["events"]} == {approval["id"]}

    # A later change under the same approved detection path remains authorized in the effective window.
    later = post_scan(client, ctx, [file_item("app.py", "v3")], change_time + timedelta(minutes=2)).get_json()
    assert later["session"]["authorization_status"] == "authorized"


def test_excluding_files_from_rule_does_not_create_deletion_or_alert(client, app):
    ctx = create_agent_system(client, name="RuleExclusionSystem")
    enable_rule(
        client,
        ctx["rule_id"],
        include_patterns=["*.py", "*.md", "*.json"],
        exclude_patterns=["logs/**", "temp/**"],
    )
    base_time = utcnow().replace(microsecond=0) - timedelta(minutes=10)
    baseline_files = [
        file_item("app.py", "v1"),
        file_item("data/sample_en.md", "sample"),
        file_item("docs/readme.md", "readme"),
    ]
    baseline = post_scan(client, ctx, baseline_files, base_time)
    assert baseline.status_code == 200, baseline.get_json()
    assert baseline.get_json()["scan"]["file_count"] == 3

    updated = client.put(f"/api/rules/{ctx['rule_id']}", json={
        "include_patterns": ["*.py"],
        "exclude_patterns": ["logs/**", "temp/**", "data/**"],
    })
    assert updated.status_code == 200, updated.get_json()

    # Agent no longer reports excluded/removed file types. That must not be treated as deletion.
    after_rule_change = post_scan(client, ctx, [file_item("app.py", "v1")], base_time + timedelta(minutes=1))
    assert after_rule_change.status_code == 200, after_rule_change.get_json()
    scan = after_rule_change.get_json()["scan"]
    assert scan["deleted_count"] == 0
    assert scan["change_count"] == 0
    assert after_rule_change.get_json()["session"] is None
    with app.app_context():
        assert Alert.query.filter_by(system_id=ctx["system_id"]).count() == 0
    sessions = client.get("/api/change-sessions", query_string={"system_id": ctx["system_id"]}).get_json()
    assert sessions["meta"]["total"] == 0

    # Real changes in files that remain in scope are still detected normally.
    changed = post_scan(client, ctx, [file_item("app.py", "v2")], base_time + timedelta(minutes=2))
    assert changed.status_code == 200, changed.get_json()
    payload = changed.get_json()
    assert payload["scan"]["modified_count"] == 1
    assert payload["scan"]["deleted_count"] == 0
    assert payload["session"]["authorization_status"] == "unauthorized"


def test_adding_file_types_to_rule_baselines_existing_files_without_added_events(client, app):
    ctx = create_agent_system(client, name="RuleExpansionSystem")
    enable_rule(
        client,
        ctx["rule_id"],
        include_patterns=["*.py"],
        exclude_patterns=["logs/**", "temp/**"],
    )
    base_time = utcnow().replace(microsecond=0) - timedelta(minutes=10)
    baseline = post_scan(client, ctx, [file_item("app.py", "v1")], base_time)
    assert baseline.status_code == 200, baseline.get_json()

    updated = client.put(f"/api/rules/{ctx['rule_id']}", json={
        "include_patterns": ["*.py", "*.md"],
        "exclude_patterns": ["logs/**", "temp/**"],
    })
    assert updated.status_code == 200, updated.get_json()
    config = client.get("/api/agent/config", headers=ctx["headers"]).get_json()
    target = next(item for item in config["systems"] if item["system_id"] == ctx["system_id"])
    scope_version = target["scope_version"]
    assert scope_version

    # README.md already existed before the rule expansion; it must enter the baseline silently.
    expanded = post_scan(
        client,
        ctx,
        [file_item("app.py", "v1"), file_item("README.md", "readme")],
        base_time + timedelta(minutes=1),
        scope_version=scope_version,
    )
    assert expanded.status_code == 200, expanded.get_json()
    scan = expanded.get_json()["scan"]
    assert scan["added_count"] == 0
    assert scan["change_count"] == 0
    assert expanded.get_json()["session"] is None

    # A genuinely new .md file on the next scan is still detected as added.
    created = post_scan(
        client,
        ctx,
        [file_item("app.py", "v1"), file_item("README.md", "readme"), file_item("系统更新监控平台.md", "new")],
        base_time + timedelta(minutes=2),
        scope_version=scope_version,
    )
    assert created.status_code == 200, created.get_json()
    payload = created.get_json()
    assert payload["scan"]["added_count"] == 1
    assert payload["session"]["authorization_status"] == "unauthorized"
    detail = client.get(f"/api/change-sessions/{payload['session']['id']}").get_json()["session"]
    assert [item["relative_path"] for item in detail["events"]] == ["系统更新监控平台.md"]


def test_failed_scan_does_not_delete_baseline(client, app):
    ctx = create_agent_system(client)
    enable_rule(client, ctx["rule_id"])
    now = utcnow().replace(microsecond=0) - timedelta(minutes=20)
    files = [file_item("a.py", "a"), file_item("b.py", "b")]
    assert post_scan(client, ctx, files, now).status_code == 200
    assert post_scan(client, ctx, [], now + timedelta(minutes=1), status="failed", error="部署路径不存在或无法访问：/opt/demo").status_code == 200

    with app.app_context():
        sessions = ChangeSession.query.filter_by(system_id=ctx["system_id"]).all()
        assert len(sessions) == 0
        failed_alert = Alert.query.filter_by(system_id=ctx["system_id"], alert_type="detection_failed").first()
        assert failed_alert is not None
        assert failed_alert.status == "open"
        system = db.session.get(MonitoredSystem, ctx["system_id"])
        assert system.path_valid is False
        assert system.latest_fingerprint is not None

    after = post_scan(client, ctx, files, now + timedelta(minutes=2))
    assert after.status_code == 200
    payload = after.get_json()
    assert payload["scan"]["change_count"] == 0
    assert payload["session"] is None
    with app.app_context():
        assert payload["scan"]["fingerprint"] == db.session.get(MonitoredSystem, ctx["system_id"]).latest_fingerprint

    # Path validation via a direct SSH/WinRM server is rejected for Agent mode with a clear message.
    validate = client.post(f"/api/systems/{ctx['system_id']}/validate-path")
    assert validate.status_code == 400
    assert "Agent" in validate.get_json()["message"]


def test_agent_authentication_config_and_disabled_scan(client, app):
    ctx = create_agent_system(client, name="AgentAuth")
    assert client.get("/api/agent/config", headers={"X-Agent-Token": "bad-token"}).status_code == 401
    assert client.post("/api/agent/heartbeat", json={"version": "1.0.0"}, headers={"X-Agent-Token": "bad"}).status_code == 401

    heartbeat = client.post("/api/agent/heartbeat", json={
        "version": "0.9.0",
        "hostname": "linux-target-01",
    }, headers=ctx["headers"])
    assert heartbeat.status_code == 200, heartbeat.get_json()
    assert heartbeat.get_json()["update_available"] is True

    config = client.get("/api/agent/config", headers=ctx["headers"])
    assert config.status_code == 200
    data = config.get_json()
    assert data["enabled"] is False
    assert data["deployment_path"] == "/opt/demo"
    assert "*.py" in data["rule"]["include"]
    assert "__pycache__/**" in data["rule"]["exclude"]
    assert ".venv/**" in data["rule"]["exclude"]

    disabled_scan = post_scan(client, ctx, [file_item("a.py", "a")], utcnow())
    assert disabled_scan.status_code == 409

    version_before = data.get("config_version")
    enabled = enable_rule(client, ctx["rule_id"])
    assert enabled["agent_install_required"] is False
    assert enabled["agent_update_required"] is True

    config_after_enable = client.get("/api/agent/config", headers=ctx["headers"]).get_json()
    assert config_after_enable["enabled"] is True
    assert config_after_enable["config_version"]
    assert config_after_enable["config_version"] != version_before

    rule_update = client.put(f"/api/rules/{ctx['rule_id']}", json={
        "include_patterns": ["*.py", "*.xyz"],
        "exclude_patterns": ["logs/**", "ignored/**"],
        "interval_seconds": 120,
        "stable_checks": 2,
        "session_window_minutes": 15,
        "enabled": True,
    })
    assert rule_update.status_code == 200
    config_after_update = client.get("/api/agent/config", headers=ctx["headers"]).get_json()
    assert config_after_update["rule"]["include"] == ["*.py", "*.xyz"]
    assert config_after_update["rule"]["exclude"] == ["logs/**", "ignored/**"]
    assert config_after_update["rule"]["interval_seconds"] == 120
    assert config_after_update["config_version"] != config_after_enable["config_version"]

    accepted = post_scan(client, ctx, [file_item("a.py", "a")], utcnow() + timedelta(seconds=1))
    assert accepted.status_code == 200
    assert accepted.get_json()["scan"]["is_baseline"] is True


def test_dashboard_and_seed_data(client, app):
    from app.seed import seed_demo_data

    with app.app_context():
        stats = seed_demo_data()
        assert stats["systems"] == 4
        assert stats["servers"] == 3
        assert stats["sessions"] == 4
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.get_json()
    assert data["counts"]["total_systems"] == 4
    assert data["counts"]["enabled_systems"] == 4
    assert data["counts"]["normal_systems"] == 2
    assert data["counts"]["changed_systems"] == 2
    assert data["counts"]["unauthorized_systems"] == 1
    assert len(data["trend"]) == 14
    assert data["latest_scan_at"] is not None
    assert data["channels"]["email"]["configured"] is False
    assert data["channels"]["teams"]["configured"] is False
    statuses = {item["name"]: item["monitor_status"]["code"] for item in data["systems"]}
    assert statuses == {
        "VEDA2": "normal",
        "ECCP": "authorized",
        "Backend": "unauthorized",
        "ETL": "normal",
    }

    alert = client.get("/api/alerts", query_string={"status": "open"}).get_json()["items"][0]
    ack = client.post(f"/api/alerts/{alert['id']}/acknowledge", json={"handled_by": "值班员", "note": "核查中"})
    assert ack.status_code == 200
    assert ack.get_json()["alert"]["status"] == "acknowledged"
    resolved = client.post(f"/api/alerts/{alert['id']}/resolve", json={"handled_by": "值班员", "note": "已确认"})
    assert resolved.status_code == 200
    assert resolved.get_json()["alert"]["status"] == "resolved"

    resent = client.post(f"/api/alerts/{alert['id']}/notify")
    assert resent.status_code == 200
    assert len(resent.get_json()["notifications"]) == 2

    test_notification = client.post("/api/notifications/test", json={"channel": "teams"})
    assert test_notification.status_code == 200
    assert test_notification.get_json()["notification"]["status"] == "skipped"

    notifications = client.get("/api/notifications").get_json()
    assert notifications["meta"]["total"] >= 6