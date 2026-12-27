import hashlib
import uuid
from datetime import timedelta

from .constants import DEFAULT_EXCLUDE_PATTERNS, DEFAULT_INCLUDE_PATTERNS
from .crypto import encrypt_json
from .extensions import db
from .models import (
    Alert,
    ApprovedChange,
    ChangeSession,
    MonitorRule,
    MonitoredSystem,
    Notification,
    Scan,
    Server,
)
from .services.agent_service import set_system_agent_token
from .services.analysis import ingest_success_report
from .services.language_rules import ensure_default_language_rules
from .utils import utcnow


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file(path, content, modified_at):
    name = path.rsplit("/", 1)[-1]
    return {
        "name": name,
        "relative_path": path,
        "size": len(content.encode("utf-8")),
        "modified_at": modified_at.isoformat().replace("+00:00", "Z"),
        "sha256": _sha(content),
    }


def _report(files, started_at, completed_at=None, status="success", error=None):
    completed = completed_at or started_at + timedelta(seconds=12)
    payload = {
        "status": status,
        "started_at": started_at.isoformat().replace("+00:00", "Z"),
        "completed_at": completed.isoformat().replace("+00:00", "Z"),
        "agent_version": "1.1.0",
        "hostname": "seed-host",
        "files": files if status == "success" else [],
    }
    if error:
        payload["error"] = error
    return payload


def _create_server(name, ip, os_type, connection_type, port, username, password, status, description):
    credential = encrypt_json({"password": password}) if password else None
    server = Server(
        name=name,
        ip_address=ip,
        os_type=os_type,
        connection_type=connection_type,
        port=port,
        username=username,
        auth_type="password" if password else "none",
        credential_ciphertext=credential,
        credential_hint="密码已加密保存" if password else "由检测代理令牌认证",
        status=status,
        last_checked_at=utcnow(),
        description=description,
    )
    db.session.add(server)
    db.session.flush()
    return server


def _create_system(name, owner, environment, language, server, path, description, include, exclude=None, version="1.1.0", installed=True):
    system = MonitoredSystem(
        name=name,
        owner=owner,
        environment=environment,
        language=language,
        server=server,
        deployment_path=path,
        description=description,
        agent_installed=installed,
        agent_version=version if installed else None,
        agent_last_seen_at=utcnow() if installed else None,
        agent_hostname=f"agent-{name.lower()}" if installed else None,
        path_valid=True,
        path_checked_at=utcnow(),
        path_validation_message="部署路径已验证且可访问",
    )
    set_system_agent_token(system)
    system.rule = MonitorRule(
        include_patterns=include,
        exclude_patterns=exclude if exclude is not None else list(DEFAULT_EXCLUDE_PATTERNS),
        interval_seconds=300,
        stable_checks=3,
        session_window_minutes=30,
        enabled=True,
    )
    db.session.add(system)
    db.session.flush()
    return system


def _create_approval(system, title, ticket, approved_by, expected, starts_at, expires_at):
    approval = ApprovedChange(
        approval_code=f"TMP-{uuid.uuid4().hex}",
        system=system,
        title=title,
        ticket_no=ticket,
        approved_by=approved_by,
        description="用于演示批准版本与实际文件 Hash 的匹配机制。",
        expected_changes=expected,
        starts_at=starts_at,
        expires_at=expires_at,
        status="active",
    )
    db.session.add(approval)
    db.session.flush()
    approval.approval_code = f"APR{approval.id:04d}"
    db.session.flush()
    return approval


def _ingest(system, files, moment):
    payload = _report(files, moment - timedelta(seconds=12), moment)
    payload["hostname"] = system.agent_hostname or "seed-host"
    return ingest_success_report(system, payload, now=moment, trigger_type="agent")


def seed_demo_data(reset=False):
    if reset:
        db.drop_all()
        db.create_all()
    elif MonitoredSystem.query.count() > 0:
        raise RuntimeError("数据库中已有业务系统数据。如需重置演示数据，请追加 --reset 参数。")

    now = utcnow().replace(microsecond=0)

    server01 = _create_server(
        "SERVER01", "10.20.1.10", "windows", "ssh", 22, "monitor", "DemoOnly!123",
        "online", "Windows 业务应用服务器（SSH 连接）",
    )
    server02 = _create_server(
        "SERVER02", "10.20.1.20", "linux", "ssh", 22, "monitor", "DemoOnly!123",
        "online", "Linux 核心业务服务器（SSH 连接）",
    )
    server03 = _create_server(
        "SERVER03", "10.20.1.30", "linux", "agent", None, None, None,
        "agent_online", "Linux ETL 服务器（仅通过检测代理通信）",
    )

    veda = _create_system(
        "VEDA2", "陈思远", "production", "C# / .NET", server01, r"D:\VEDA2",
        "生产环境核心业务系统，已纳入发布审批基线。",
        ["*.exe", "*.dll", "*.json"],
        ["logs/**", "temp/**", "cache/**", "runtimes/**"],
    )
    eccp = _create_system(
        "ECCP", "林晓雨", "production", "C# / .NET", server01, r"D:\ECCP",
        "客户协同平台，当前检测代理待升级至 1.0.0。",
        ["*.exe", "*.dll", "*.json"],
        ["logs/**", "temp/**", "cache/**"],
        version="0.9.0",
    )
    backend = _create_system(
        "Backend", "周子昂", "production", "Java", server02, "/opt/backend",
        "订单与网关后端服务，出现未匹配审批记录的部署变更。",
        ["*.jar", "*.yml", "*.properties"],
        ["logs/**", "temp/**", "cache/**"],
    )
    etl = _create_system(
        "ETL", "许安然", "production", "Python", server03, "/opt/etl",
        "数据清洗与调度任务，通过 Agent 连接并正常运行。",
        ["*.py", "*.json", "*.sql"],
        ["logs/**", "temp/**", "cache/**", "__pycache__/**"],
    )

    # VEDA2：一个已匹配批准记录并稳定下来的已授权变更
    veda_old_dll = _sha("veda-2.3.1")
    veda_new_dll = _sha("veda-2.4.0")
    veda_new_feature = _sha("new-feature-2.4.0")
    veda_baseline = [
        _file("bin/VEDA2.exe", "veda-exe-2.3.1", now - timedelta(days=5)),
        _file("bin/VEDA2.dll", "veda-2.3.1", now - timedelta(days=5)),
        _file("config/app.json", "{\"version\":\"2.3.1\"}", now - timedelta(days=5)),
    ]
    _ingest(veda, veda_baseline, now - timedelta(days=4))
    _create_approval(
        veda,
        "VEDA2 2.4.0 正式版本发布",
        "CHG-2026-1201",
        "王总监",
        [
            {"path": "bin/VEDA2.dll", "change_type": "modified", "before_sha256": veda_old_dll, "after_sha256": veda_new_dll},
            {"path": "bin/NewFeature.dll", "change_type": "added", "after_sha256": veda_new_feature},
        ],
        now - timedelta(days=3),
        now + timedelta(days=7),
    )
    veda_changed = [
        _file("bin/VEDA2.exe", "veda-exe-2.3.1", now - timedelta(days=5)),
        _file("bin/VEDA2.dll", "veda-2.4.0", now - timedelta(days=2)),
        _file("bin/NewFeature.dll", "new-feature-2.4.0", now - timedelta(days=2)),
        _file("config/app.json", "{\"version\":\"2.3.1\"}", now - timedelta(days=5)),
    ]
    for offset in (0, 5, 10, 15):
        _ingest(veda, veda_changed, now - timedelta(days=2) + timedelta(minutes=offset))

    # Backend：较早的一条未授权变更（用于趋势图），随后被人工解决
    backend_early_base = [
        _file("app/backend.jar", "backend-1.9.0-rc0", now - timedelta(days=10)),
        _file("config/application.yml", "server.port=8080", now - timedelta(days=10)),
        _file("lib/common.jar", "common-1.9.0", now - timedelta(days=10)),
    ]
    _ingest(backend, backend_early_base, now - timedelta(days=9))
    backend_early_change = [
        _file("app/backend.jar", "backend-1.9.0-rc1", now - timedelta(days=8)),
        _file("config/application.yml", "server.port=8080", now - timedelta(days=10)),
        _file("lib/common.jar", "common-1.9.0", now - timedelta(days=10)),
    ]
    for offset in (0, 5, 10, 15):
        _ingest(backend, backend_early_change, now - timedelta(days=8) + timedelta(minutes=offset))

    # Backend：当前仍在观察期的疑似未授权变更
    backend_base = [
        _file("app/backend.jar", "backend-1.9.0-rc1", now - timedelta(days=3)),
        _file("config/application.yml", "server.port=8080", now - timedelta(days=3)),
        _file("lib/common.jar", "common-1.9.0", now - timedelta(days=3)),
    ]
    _ingest(backend, backend_base, now - timedelta(days=2, hours=3))
    backend_changed = [
        _file("app/backend.jar", "backend-1.9.0-unknown", now - timedelta(hours=3)),
        _file("config/application.yml", "server.port=8080", now - timedelta(days=3)),
        _file("lib/common.jar", "common-1.9.0", now - timedelta(days=3)),
        _file("plugins/audit-plugin.jar", "audit-plugin-0.1", now - timedelta(hours=3)),
    ]
    _ingest(backend, backend_changed, now - timedelta(hours=2, minutes=30))
    _ingest(backend, backend_changed, now - timedelta(hours=2, minutes=25))

    # ECCP：匹配批准记录、但尚未满足 3 次无变化检查，状态为“观察中”
    eccp_base = [
        _file("ECCP.exe", "eccp-exe-fixed", now - timedelta(days=4)),
        _file("ECCP.Core.dll", "eccp-core-3.1", now - timedelta(days=4)),
    ]
    _ingest(eccp, eccp_base, now - timedelta(days=3))
    _create_approval(
        eccp,
        "ECCP 3.2 补丁窗口",
        "CHG-2026-1220",
        "赵经理",
        [
            {"path": "ECCP.Core.dll", "change_type": "modified", "before_sha256": _sha("eccp-core-3.1"), "after_sha256": _sha("eccp-core-3.2")},
            {"path": "ECCP.Web.dll", "change_type": "added", "after_sha256": _sha("eccp-web-3.2")},
        ],
        now - timedelta(days=2),
        now + timedelta(days=5),
    )
    eccp_changed = [
        _file("ECCP.exe", "eccp-exe-fixed", now - timedelta(days=4)),
        _file("ECCP.Core.dll", "eccp-core-3.2", now - timedelta(days=1)),
        _file("ECCP.Web.dll", "eccp-web-3.2", now - timedelta(days=1)),
    ]
    for offset in (0, 5, 10):
        _ingest(eccp, eccp_changed, now - timedelta(days=1) + timedelta(minutes=offset))

    # ETL：基线之后保持稳定
    etl_baseline = [
        _file("jobs/daily_etl.py", "def run(): return True", now - timedelta(days=2)),
        _file("config/pipeline.json", "{\"workers\":4}", now - timedelta(days=2)),
    ]
    _ingest(etl, etl_baseline, now - timedelta(days=1))
    _ingest(etl, etl_baseline, now - timedelta(hours=2))

    # 将模拟告警时间对齐到对应会话，并解决掉最早的一条演示告警
    backend_alerts = (
        Alert.query.join(MonitoredSystem)
        .filter(MonitoredSystem.id == backend.id, Alert.alert_type == "unauthorized_change")
        .order_by(Alert.id.asc())
        .all()
    )
    for alert in backend_alerts:
        if alert.session:
            alert.created_at = alert.session.last_change_at
            alert.updated_at = alert.session.last_change_at
            for record in alert.notifications:
                record.created_at = alert.created_at
    if len(backend_alerts) >= 2:
        old_alert = backend_alerts[0]
        old_alert.status = "resolved"
        old_alert.acknowledged_at = old_alert.created_at + timedelta(minutes=30)
        old_alert.resolved_at = old_alert.created_at + timedelta(hours=1)
        old_alert.handled_by = "安全值班组"
        old_alert.handle_note = "已确认由供应商临时补丁引起，补充审批记录后关闭。"

    # 添加一条历史检测失败告警，展示已恢复的处理记录
    failure_alert = Alert(
        alert_code=f"TMP-{uuid.uuid4().hex}",
        system_id=eccp.id,
        alert_type="detection_failed",
        severity="high",
        status="resolved",
        title=f"检测失败 - {eccp.name}",
        message="历史检测曾因目录权限不足失败，历史基线未被修改；权限修复后已恢复检测。",
        created_at=now - timedelta(days=3, hours=2),
        acknowledged_at=now - timedelta(days=3, hours=1, minutes=50),
        resolved_at=now - timedelta(days=3, hours=1),
        handled_by="运维值班组",
        handle_note="已补充目录读取权限并验证通过。",
    )
    db.session.add(failure_alert)
    db.session.flush()
    failure_alert.alert_code = f"ALT{failure_alert.id:05d}"
    db.session.flush()
    db.session.add(
        Notification(
            alert_id=failure_alert.id,
            system_id=eccp.id,
            channel="email",
            recipient="ops@example.com",
            subject=f"[HIGH] {failure_alert.title}",
            body=failure_alert.message,
            status="skipped",
            error_message="演示环境未配置 SMTP_HOST",
            created_at=failure_alert.created_at,
        )
    )

    # 刷新代理心跳，确保演示数据中 Agent 状态为在线
    for system in (veda, eccp, backend, etl):
        system.agent_last_seen_at = now
        if system.server.connection_type == "agent":
            system.server.status = "agent_online"
            system.server.last_checked_at = now

    db.session.commit()
    ensure_default_language_rules()
    return {
        "servers": Server.query.count(),
        "systems": MonitoredSystem.query.count(),
        "sessions": ChangeSession.query.count(),
        "alerts": Alert.query.count(),
        "notifications": Notification.query.count(),
    }