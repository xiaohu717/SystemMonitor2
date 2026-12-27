import time

from ..extensions import db
from ..models import Scan, Server
from ..utils import iso, utcnow
from .agent_deploy import deploy_server_agent, reset_server_detection_data
from .agent_service import ensure_server_agent, set_server_agent_token, server_agent_is_online
from .audit import record_audit_event


class ServerAgentDeployError(RuntimeError):
    def __init__(self, message, reset_counts=None, deployment=None):
        super().__init__(message)
        self.message = message
        self.reset_counts = reset_counts or {}
        self.deployment = deployment or {}


def reinstall_server_agent(server, base_url: str, timeout: int = 120):
    ensure_server_agent(server)
    systems = list(server.systems)
    system_ids = [item.id for item in systems]
    had_previous_data = bool(
        (server.agent and server.agent.installed)
        or any(item.agent_installed or item.agent_last_seen_at for item in systems)
        or (
            system_ids
            and Scan.query.filter(Scan.system_id.in_(system_ids), Scan.status == "success").first() is not None
        )
    )
    reset_counts = reset_server_detection_data(server)
    token = set_server_agent_token(server)
    db.session.commit()

    record_audit_event(
        "info",
        "install",
        "install.start",
        f"开始一键安装检测程序：{server.name}（{server.ip_address}）",
        request_payload={
            "server_id": server.id,
            "server_name": server.name,
            "server_ip": server.ip_address,
            "os_type": server.os_type,
            "connection_type": server.connection_type,
            "server_url": base_url.rstrip("/"),
            "had_previous_data": had_previous_data,
            "reset_counts": reset_counts,
            "token_rotated": True,
            "systems": [
                {
                    "system_id": item.id,
                    "system_name": item.name,
                    "enabled": bool(item.rule and item.rule.enabled),
                    "deployment_path": item.deployment_path,
                }
                for item in systems
            ],
        },
        entity_id=server.id,
    )

    try:
        deployment = deploy_server_agent(server, base_url, token, timeout=timeout)
    except Exception as exc:
        error_text = str(exc)
        record_audit_event(
            "error",
            "install",
            "install.result",
            f"一键安装失败：{error_text}",
            response_payload={"reason": error_text, "reset_counts": reset_counts},
            status_code=500,
            entity_id=server.id,
            error_message=error_text,
        )
        raise ServerAgentDeployError(error_text, reset_counts=reset_counts) from exc

    enabled_count = sum(1 for item in systems if item.rule and item.rule.enabled)
    record_audit_event(
        "info",
        "install",
        "install.wait",
        f"安装命令已完成，正在等待检测程序心跳与首次检测结果（已启用系统 {enabled_count} 个）…",
        response_payload={
            "server_id": server.id,
            "systems_count": len(systems),
            "enabled_systems_count": enabled_count,
            "wait_timeout_seconds": 20,
        },
        entity_id=server.id,
    )

    current_server = db.session.get(Server, server.id)
    verification_systems = []
    agent_ready = False
    all_enabled_scanned = False
    deadline = time.time() + 20
    while time.time() < deadline:
        db.session.rollback()
        current_server = db.session.get(Server, server.id)
        enabled_systems = [item for item in current_server.systems if item.rule and item.rule.enabled]
        verification_systems = []
        all_enabled_scanned = True
        for item in enabled_systems:
            latest_scan = (
                Scan.query.filter_by(system_id=item.id, status="success")
                .order_by(Scan.completed_at.desc(), Scan.id.desc())
                .first()
            )
            if item.last_success_at and latest_scan:
                verification_systems.append({
                    "system_id": item.id,
                    "system_name": item.name,
                    "scan_received": True,
                    "scan_id": latest_scan.id,
                    "file_count": latest_scan.file_count,
                    "fingerprint": latest_scan.fingerprint,
                    "completed_at": iso(latest_scan.completed_at),
                })
            else:
                all_enabled_scanned = False
                verification_systems.append({
                    "system_id": item.id,
                    "system_name": item.name,
                    "scan_received": False,
                    "scan_id": None,
                    "file_count": 0,
                    "fingerprint": None,
                    "completed_at": None,
                })
        agent = current_server.agent
        agent_ready = bool(agent and agent.installed and agent.last_seen_at)
        if agent_ready and (not enabled_systems or all_enabled_scanned):
            break
        time.sleep(0.4)

    current_server = db.session.get(Server, server.id)
    enabled_count = sum(1 for item in current_server.systems if item.rule and item.rule.enabled)
    scanned_count = sum(1 for item in verification_systems if item.get("scan_received"))
    agent = current_server.agent
    agent_online = bool(agent and server_agent_is_online(agent, current_server))
    agent_last_seen_at = iso(agent.last_seen_at) if agent and agent.last_seen_at else None
    verification_data = {
        "agent_ready": agent_ready,
        "agent_online": agent_online,
        "agent_last_seen_at": agent_last_seen_at,
        "enabled_systems": enabled_count,
        "scanned_systems": scanned_count,
        "systems": verification_systems,
    }
    verification_ok = agent_ready and (not enabled_count or all_enabled_scanned)
    record_audit_event(
        "info" if verification_ok else "warning",
        "install",
        "install.verify",
        f"安装验证：代理在线={'是' if agent_ready else '否'}，已完成首检 {scanned_count}/{enabled_count} 个系统",
        response_payload=verification_data,
        status_code=200 if verification_ok else 500,
        entity_id=server.id,
    )

    if not agent_ready:
        reason = "检测程序安装命令已执行，但未在 20 秒内收到代理心跳"
        record_audit_event(
            "error",
            "install",
            "install.result",
            f"一键安装失败：{reason}",
            response_payload={"reason": reason, "verification": verification_data},
            status_code=500,
            entity_id=server.id,
            error_message=reason,
        )
        raise ServerAgentDeployError(
            reason,
            reset_counts=reset_counts,
            deployment=deployment,
        )
    if enabled_count and not all_enabled_scanned:
        reason = f"检测程序已上线，但未在 20 秒内收到全部 {enabled_count} 个已启用系统的检测结果"
        record_audit_event(
            "error",
            "install",
            "install.result",
            f"一键安装失败：{reason}",
            response_payload={"reason": reason, "verification": verification_data},
            status_code=500,
            entity_id=server.id,
            error_message=reason,
        )
        raise ServerAgentDeployError(
            reason,
            reset_counts=reset_counts,
            deployment=deployment,
        )

    if had_previous_data:
        message = "该服务器检测数据已重置，检测程序已重新安装并完成首次检测"
    elif enabled_count:
        message = f"检测程序已安装并在目标服务器启动，已完成 {enabled_count} 个业务系统的首次检测"
    else:
        message = "检测程序已安装并启动；当前没有启用的业务系统，请先启用监控规则"

    result = {
        "message": message,
        "deployment": deployment,
        "reset": {
            "performed": had_previous_data,
            "counts": reset_counts,
            "token_rotated": True,
        },
        "verification": verification_data,
        "server_id": current_server.id,
    }
    record_audit_event(
        "info",
        "install",
        "install.result",
        f"一键安装完成：{message}",
        response_payload=result,
        entity_id=server.id,
    )
    return result
