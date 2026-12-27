from sqlalchemy import func

from .constants import (
    ALERT_SEVERITIES,
    ALERT_STATUSES,
    ALERT_TYPES,
    AUTH_TYPES,
    AUTHORIZATION_STATUSES,
    CHANGE_TYPES,
    CONNECTION_TYPES,
    ENVIRONMENTS,
    NOTIFICATION_CHANNELS,
    NOTIFICATION_STATUSES,
    OS_TYPES,
    SESSION_STATUSES,
    SYSTEM_STATUSES,
)
from .models import Alert, ChangeSession, MonitorRule, Scan
from .services.agent_service import agent_info, server_agent_info
from .utils import ensure_utc, iso, utcnow


def server_to_dict(server,systems_count=None):
    return {
        "id": server.id,
        "name": server.name,
        "ip_address": server.ip_address,
        "os_type": server.os_type,
        "os_label": OS_TYPES.get(server.os_type, server.os_type),
        "connection_type": server.connection_type,
        "connection_label": CONNECTION_TYPES.get(server.connection_type, server.connection_type),
        "port": server.port,
        "username": server.username,
        "auth_type": server.auth_type,
        "auth_label": AUTH_TYPES.get(server.auth_type, server.auth_type),
        "has_credentials": bool(server.credential_ciphertext),
        "credential_hint": server.credential_hint,
        "status": server.status,
        "last_checked_at": iso(server.last_checked_at),
        "last_error": server.last_error,
        "description": server.description,
        "systems_count": systems_count if systems_count is not None else len(server.systems),
        "agent": server_agent_info(server),
        "created_at": iso(server.created_at),
        "updated_at": iso(server.updated_at),
    }


def rule_to_dict(rule):
    return {
        "id": rule.id,
        "system_id": rule.system_id,
        "system_name": rule.system.name if rule.system else None,
        "include_patterns": rule.include_patterns or [],
        "exclude_patterns": rule.exclude_patterns or [],
        "interval_seconds": rule.interval_seconds,
        "stable_checks": rule.stable_checks,
        "session_window_minutes": rule.session_window_minutes,
        "enabled": rule.enabled,
        "last_run_at": iso(rule.last_run_at),
        "created_at": iso(rule.created_at),
        "updated_at": iso(rule.updated_at),
    }


def system_monitor_status(system):
    if not system.rule or not system.rule.enabled:
        return {"code": "disabled", "label": SYSTEM_STATUSES["disabled"], "tone": "neutral"}
    latest_scan = (
        Scan.query.filter_by(system_id=system.id)
        .order_by(Scan.completed_at.desc(), Scan.id.desc())
        .first()
    )
    if not latest_scan:
        return {"code": "pending", "label": SYSTEM_STATUSES["pending"], "tone": "neutral"}
    if latest_scan.status == "failed":
        return {"code": "failed", "label": SYSTEM_STATUSES["failed"], "tone": "danger"}
    latest_session = (
        ChangeSession.query.filter_by(system_id=system.id)
        .order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc())
        .first()
    )
    if latest_session and latest_session.status in ("active", "stabilizing"):
        if latest_session.authorization_status == "unauthorized":
            return {"code": "unauthorized", "label": SYSTEM_STATUSES["unauthorized"], "tone": "danger"}
        if latest_session.authorization_status == "pending":
            return {"code": "pending_confirmation", "label": SYSTEM_STATUSES["pending_confirmation"], "tone": "warning"}
        return {"code": "authorized", "label": SYSTEM_STATUSES["authorized"], "tone": "info"}
    open_unauthorized = Alert.query.filter(
        Alert.system_id == system.id,
        Alert.alert_type == "unauthorized_change",
        Alert.status != "resolved",
    ).first()
    if open_unauthorized:
        return {"code": "unauthorized", "label": SYSTEM_STATUSES["unauthorized"], "tone": "danger"}
    return {"code": "normal", "label": SYSTEM_STATUSES["normal"], "tone": "success"}


def system_to_dict(system, detail=False):
    open_alert_count = Alert.query.filter(Alert.system_id == system.id, Alert.status != "resolved").count()
    result = {
        "id": system.id,
        "name": system.name,
        "owner": system.owner,
        "environment": system.environment,
        "environment_label": ENVIRONMENTS.get(system.environment, system.environment),
        "language": system.language,
        "server_id": system.server_id,
        "server": {
            "id": system.server.id,
            "name": system.server.name,
            "ip_address": system.server.ip_address,
            "os_type": system.server.os_type,
            "connection_type": system.server.connection_type,
        } if system.server else None,
        "deployment_path": system.deployment_path,
        "description": system.description,
        "path_valid": system.path_valid,
        "path_checked_at": iso(system.path_checked_at),
        "path_validation_message": system.path_validation_message,
        "latest_fingerprint": system.latest_fingerprint,
        "last_scan_at": iso(system.last_scan_at),
        "last_success_at": iso(system.last_success_at),
        "rule": rule_to_dict(system.rule) if system.rule else None,
        "agent": agent_info(system),
        "monitor_status": system_monitor_status(system),
        "open_alert_count": open_alert_count,
        "created_at": iso(system.created_at),
        "updated_at": iso(system.updated_at),
    }
    if detail:
        scans = (
            Scan.query.filter_by(system_id=system.id)
            .order_by(Scan.completed_at.desc(), Scan.id.desc())
            .limit(8)
            .all()
        )
        sessions = (
            ChangeSession.query.filter_by(system_id=system.id)
            .order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc())
            .limit(6)
            .all()
        )
        result["recent_scans"] = [scan_to_dict(item) for item in scans]
        result["recent_sessions"] = [session_to_dict(item) for item in sessions]
    return result


def scan_to_dict(scan, include_files=False):
    data = {
        "id": scan.id,
        "system_id": scan.system_id,
        "system_name": scan.system.name if scan.system else None,
        "status": scan.status,
        "trigger_type": scan.trigger_type,
        "started_at": iso(scan.started_at),
        "completed_at": iso(scan.completed_at),
        "duration_ms": scan.duration_ms,
        "fingerprint": scan.fingerprint,
        "file_count": scan.file_count,
        "total_size": scan.total_size,
        "added_count": scan.added_count,
        "modified_count": scan.modified_count,
        "deleted_count": scan.deleted_count,
        "change_count": scan.added_count + scan.modified_count + scan.deleted_count,
        "is_baseline": scan.is_baseline,
        "agent_version": scan.agent_version,
        "error_message": scan.error_message,
        "created_at": iso(scan.created_at),
    }
    if include_files:
        data["files"] = [scan_file_to_dict(item) for item in scan.files]
        data["events"] = [event_to_dict(item) for item in scan.events]
    return data


def scan_file_to_dict(item):
    return {
        "id": item.id,
        "name": item.name,
        "relative_path": item.relative_path,
        "size": item.size,
        "modified_at": iso(item.modified_at),
        "sha256": item.sha256,
        "change_type": item.change_type,
        "collected_at": iso(item.collected_at),
    }


def session_to_dict(session, include_events=False):
    data = {
        "id": session.id,
        "session_code": session.session_code,
        "system_id": session.system_id,
        "system_name": session.system.name if session.system else None,
        "server_id": session.system.server_id if session.system else None,
        "server_name": session.system.server.name if session.system and session.system.server else None,
        "status": session.status,
        "status_label": SESSION_STATUSES.get(session.status, session.status),
        "authorization_status": session.authorization_status,
        "authorization_label": AUTHORIZATION_STATUSES.get(session.authorization_status, session.authorization_status),
        "started_at": iso(session.started_at),
        "last_change_at": iso(session.last_change_at),
        "stabilized_at": iso(session.stabilized_at),
        "stable_run_count": session.stable_run_count,
        "change_count": session.change_count,
        "added_count": session.added_count,
        "modified_count": session.modified_count,
        "deleted_count": session.deleted_count,
        "scan_count": session.scan_count,
        "created_at": iso(session.created_at),
        "updated_at": iso(session.updated_at),
    }
    if include_events:
        data["events"] = [event_to_dict(item) for item in session.events]
        data["alerts"] = [alert_to_dict(item) for item in session.alerts]
    return data


def event_to_dict(event):
    return {
        "id": event.id,
        "session_id": event.session_id,
        "scan_id": event.scan_id,
        "system_id": event.system_id,
        "system_name": event.scan.system.name if event.scan and event.scan.system else None,
        "relative_path": event.relative_path,
        "file_name": event.file_name,
        "change_type": event.change_type,
        "change_type_label": CHANGE_TYPES.get(event.change_type, event.change_type),
        "before_size": event.before_size,
        "after_size": event.after_size,
        "before_modified_at": iso(event.before_modified_at),
        "after_modified_at": iso(event.after_modified_at),
        "before_sha256": event.before_sha256,
        "after_sha256": event.after_sha256,
        "authorization_status": event.authorization_status,
        "authorization_label": AUTHORIZATION_STATUSES.get(event.authorization_status, event.authorization_status),
        "authorization_note": event.authorization_note,
        "approved_change_id": event.approved_change_id,
        "approved_change_code": event.approved_change.approval_code if event.approved_change else None,
        "detected_at": iso(event.detected_at),
    }


def approval_effective_status(approval):
    if approval.status == "active" and approval.expires_at and ensure_utc(approval.expires_at) < utcnow():
        return "expired"
    return approval.status


def approval_to_dict(approval):
    status = approval_effective_status(approval)
    return {
        "id": approval.id,
        "approval_code": approval.approval_code,
        "system_id": approval.system_id,
        "system_name": approval.system.name if approval.system else None,
        "title": approval.title,
        "ticket_no": approval.ticket_no,
        "description": approval.description,
        "approved_by": approval.approved_by,
        "deployment_path": approval.deployment_path or (approval.system.deployment_path if approval.system else None),
        "expected_changes": approval.expected_changes or [],
        "starts_at": iso(approval.starts_at),
        "expires_at": iso(approval.expires_at),
        "status": status,
        "created_at": iso(approval.created_at),
        "updated_at": iso(approval.updated_at),
    }


def alert_to_dict(alert, include_notifications=False):
    data = {
        "id": alert.id,
        "alert_code": alert.alert_code,
        "system_id": alert.system_id,
        "system_name": alert.system.name if alert.system else None,
        "server_name": alert.system.server.name if alert.system and alert.system.server else None,
        "session_id": alert.session_id,
        "session_code": alert.session.session_code if alert.session else None,
        "scan_id": alert.scan_id,
        "alert_type": alert.alert_type,
        "alert_type_label": ALERT_TYPES.get(alert.alert_type, alert.alert_type),
        "severity": alert.severity,
        "severity_label": ALERT_SEVERITIES.get(alert.severity, alert.severity),
        "status": alert.status,
        "status_label": ALERT_STATUSES.get(alert.status, alert.status),
        "title": alert.title,
        "message": alert.message,
        "handled_by": alert.handled_by,
        "handle_note": alert.handle_note,
        "acknowledged_at": iso(alert.acknowledged_at),
        "resolved_at": iso(alert.resolved_at),
        "created_at": iso(alert.created_at),
        "updated_at": iso(alert.updated_at),
        "notification_count": len(alert.notifications),
    }
    if include_notifications:
        data["notifications"] = [notification_to_dict(item) for item in alert.notifications]
    return data


def notification_to_dict(record):
    return {
        "id": record.id,
        "alert_id": record.alert_id,
        "alert_code": record.alert.alert_code if record.alert else None,
        "alert_title": record.alert.title if record.alert else None,
        "system_id": record.system_id,
        "system_name": record.system.name if record.system else None,
        "channel": record.channel,
        "channel_label": NOTIFICATION_CHANNELS.get(record.channel, record.channel),
        "recipient": record.recipient,
        "subject": record.subject,
        "body": record.body,
        "status": record.status,
        "status_label": NOTIFICATION_STATUSES.get(record.status, record.status),
        "provider_response": record.provider_response,
        "error_message": record.error_message,
        "sent_at": iso(record.sent_at),
        "created_at": iso(record.created_at),
    }