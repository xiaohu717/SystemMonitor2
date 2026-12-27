import hashlib
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request

from ..extensions import db
from ..models import MonitoredSystem, ServerAgent
from ..services.agent_service import (
    agent_update_available,
    mark_agent_heartbeat,
    mark_server_agent_heartbeat,
)
from ..services.agent_urls import resolve_agent_base_url
from ..services.analysis import ingest_success_report, record_failed_scan
from ..utils import ApiError, iso, utcnow

bp = Blueprint("agent", __name__)


def _authenticate_agent():
    token = (request.headers.get("X-Agent-Token") or "").strip()
    if not token:
        raise ApiError("缺少检测代理令牌", 401)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    server_agent = ServerAgent.query.filter_by(token_hash=token_hash).first()
    if server_agent:
        return "server", server_agent
    system = MonitoredSystem.query.filter_by(agent_token_hash=token_hash).first()
    if system:
        return "system", system
    raise ApiError("检测代理令牌无效或已被轮换", 401)


def _agent_asset(name):
    project_root = Path(__file__).resolve().parents[3]
    return project_root / "agent" / name


def _system_config(system):
    rule = system.rule
    return {
        "system_id": system.id,
        "system_name": system.name,
        "deployment_path": system.deployment_path,
        "enabled": bool(rule and rule.enabled),
        "config_version": iso(rule.updated_at) if rule and rule.updated_at else None,
        "scope_version": rule.scope_version if rule else None,
        "rule": {
            "include": (rule.include_patterns if rule else []),
            "exclude": (rule.exclude_patterns if rule else []),
            "interval_seconds": rule.interval_seconds if rule else 300,
            "stable_checks": rule.stable_checks if rule else 3,
            "session_window_minutes": rule.session_window_minutes if rule else 30,
        },
    }


@bp.get("/config")
def agent_config():
    scope, subject = _authenticate_agent()
    latest_version = current_app.config["AGENT_LATEST_VERSION"]
    heartbeat_interval = current_app.config["AGENT_HEARTBEAT_INTERVAL_SECONDS"]

    if scope == "server":
        server = subject.server
        base = resolve_agent_base_url(server)
        systems = MonitoredSystem.query.filter_by(server_id=server.id).order_by(MonitoredSystem.id.asc()).all()
        return jsonify({
            "agent_scope": "server",
            "server_id": server.id,
            "server_name": server.name,
            "systems": [_system_config(item) for item in systems],
            "latest_version": latest_version,
            "update_available": agent_update_available(subject.version),
            "download_url": f"{base}/api/agent/source",
            "heartbeat_interval_seconds": heartbeat_interval,
        })

    # Legacy per-system token remains supported for old installed agents.
    system = subject
    base = resolve_agent_base_url(system.server)
    data = _system_config(system)
    data.update({
        "agent_scope": "system",
        "systems": [_system_config(system)],
        "latest_version": latest_version,
        "update_available": agent_update_available(system.agent_version),
        "download_url": f"{base}/api/agent/source",
        "heartbeat_interval_seconds": heartbeat_interval,
    })
    return jsonify(data)


@bp.post("/heartbeat")
def agent_heartbeat():
    scope, subject = _authenticate_agent()
    payload = request.get_json(silent=True) or {}
    try:
        if scope == "server":
            mark_server_agent_heartbeat(subject, payload)
            version = subject.version
        else:
            mark_agent_heartbeat(subject, payload)
            version = subject.agent_version
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    db.session.commit()
    return jsonify({
        "ok": True,
        "scope": scope,
        "server_time": iso(utcnow()),
        "latest_version": current_app.config["AGENT_LATEST_VERSION"],
        "update_available": agent_update_available(version),
        "config_interval_seconds": current_app.config["AGENT_HEARTBEAT_INTERVAL_SECONDS"],
    })


@bp.post("/scan")
def agent_scan():
    scope, subject = _authenticate_agent()
    payload = request.get_json(silent=True) or {}

    if scope == "server":
        server_agent = subject
        try:
            payload_system_id = int(payload.get("system_id"))
        except (TypeError, ValueError) as exc:
            raise ApiError("服务器检测代理上报结果必须包含有效的 system_id", 400) from exc
        system = MonitoredSystem.query.filter_by(id=payload_system_id, server_id=server_agent.server_id).first()
        if not system:
            raise ApiError("检测代理无权访问该业务系统", 403)
        version = str(payload.get("agent_version") or "").strip()
        if version:
            mark_server_agent_heartbeat(server_agent, {"version": version, "hostname": payload.get("hostname")})
    else:
        system = subject
        if payload.get("system_id") is not None and str(payload.get("system_id")) != str(system.id):
            raise ApiError("检测代理无权访问该业务系统", 403)
        version = str(payload.get("agent_version") or "").strip()
        if version:
            mark_agent_heartbeat(system, {"version": version, "hostname": payload.get("hostname")})

    if not system.rule or not system.rule.enabled:
        raise ApiError("该业务系统监控已停用，检测结果未接收", 409)

    try:
        if payload.get("status") == "failed":
            scan, alert = record_failed_scan(system, payload)
            db.session.commit()
            return jsonify({
                "ok": True,
                "accepted": True,
                "status": "failed",
                "system_id": system.id,
                "system_name": system.name,
                "scan": {"id": scan.id, "status": scan.status, "error_message": scan.error_message},
                "alert": {"id": alert.id, "alert_code": alert.alert_code, "status": alert.status},
                "message": "检测失败已记录，历史基线保持不变",
            })

        scan, session, changes = ingest_success_report(system, payload, trigger_type="agent")
        db.session.commit()
        return jsonify({
            "ok": True,
            "accepted": True,
            "status": "success",
            "system_id": system.id,
            "system_name": system.name,
            "scan": {
                "id": scan.id,
                "status": scan.status,
                "fingerprint": scan.fingerprint,
                "file_count": scan.file_count,
                "is_baseline": scan.is_baseline,
                "added_count": scan.added_count,
                "modified_count": scan.modified_count,
                "deleted_count": scan.deleted_count,
                "change_count": len(changes),
            },
            "session": {
                "id": session.id,
                "session_code": session.session_code,
                "status": session.status,
                "authorization_status": session.authorization_status,
                "change_count": session.change_count,
                "stable_run_count": session.stable_run_count,
            } if session else None,
            "message": "基线已建立" if scan.is_baseline else ("检测完成，发现文件变化" if changes else "检测完成，部署内容无变化"),
        })
    except ValueError as exc:
        db.session.rollback()
        raise ApiError(str(exc)) from exc


@bp.get("/source")
def agent_source():
    source = _agent_asset("systemmonitor_agent.py")
    if not source.exists():
        raise ApiError("检测代理程序文件不存在", 404)
    response = Response(source.read_text(encoding="utf-8"), mimetype="text/x-python")
    response.headers["Content-Disposition"] = 'inline; filename="systemmonitor_agent.py"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/install.sh")
def install_linux():
    script = _agent_asset("install_linux.sh")
    if not script.exists():
        raise ApiError("Linux 安装脚本不存在", 404)
    response = Response(script.read_text(encoding="utf-8"), mimetype="text/x-shellscript")
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/install.ps1")
def install_windows():
    script = _agent_asset("install_windows.ps1")
    if not script.exists():
        raise ApiError("Windows 安装脚本不存在", 404)
    response = Response(script.read_text(encoding="utf-8"), mimetype="text/plain")
    response.headers["Cache-Control"] = "no-store"
    return response