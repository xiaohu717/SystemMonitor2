from collections import defaultdict
from datetime import timedelta

from flask import Blueprint, jsonify
from sqlalchemy import func

from ..extensions import db
from ..models import Alert, ChangeSession, MonitoredSystem, Scan, Server
from ..serializers import alert_to_dict, session_to_dict, system_to_dict
from ..services.notifications import channel_configuration
from ..utils import ensure_utc, iso, utcnow

bp = Blueprint("dashboard", __name__)

STATUS_PRIORITY = {
    "unauthorized": 0,
    "failed": 1,
    "pending_confirmation": 2,
    "authorized": 3,
    "pending": 4,
    "disabled": 5,
    "normal": 6,
}


@bp.get("/summary")
def dashboard_summary():
    systems = MonitoredSystem.query.order_by(MonitoredSystem.id.asc()).all()
    serialized_systems = [system_to_dict(item) for item in systems]
    status_counts = defaultdict(int)
    for item in serialized_systems:
        status_counts[item["monitor_status"]["code"]] += 1

    enabled_count = sum(1 for item in systems if item.rule and item.rule.enabled)
    active_session_system_ids = {
        row[0]
        for row in db.session.query(ChangeSession.system_id)
        .filter(ChangeSession.status.in_(["active", "stabilizing"]))
        .distinct()
        .all()
    }
    unresolved_unauthorized_systems = {
        row[0]
        for row in db.session.query(Alert.system_id)
        .filter(Alert.alert_type == "unauthorized_change", Alert.status != "resolved")
        .distinct()
        .all()
    }
    open_alert_count = Alert.query.filter(Alert.status != "resolved").count()

    latest_scan_at = db.session.query(func.max(Scan.completed_at)).scalar()
    latest_change_at = db.session.query(func.max(ChangeSession.last_change_at)).scalar()

    now = utcnow()
    start_day = (now - timedelta(days=13)).replace(hour=0, minute=0, second=0, microsecond=0)
    day_keys = [(start_day + timedelta(days=index)).date().isoformat() for index in range(14)]
    changes_by_day = {key: 0 for key in day_keys}
    unauthorized_by_day = {key: 0 for key in day_keys}

    sessions = ChangeSession.query.filter(ChangeSession.last_change_at >= start_day).all()
    for session in sessions:
        key = ensure_utc(session.last_change_at).date().isoformat()
        if key in changes_by_day:
            changes_by_day[key] += 1
    alerts = Alert.query.filter(Alert.created_at >= start_day).all()
    for alert in alerts:
        if alert.alert_type != "unauthorized_change":
            continue
        key = ensure_utc(alert.created_at).date().isoformat()
        if key in unauthorized_by_day:
            unauthorized_by_day[key] += 1

    recent_alerts = Alert.query.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(8).all()
    recent_sessions = (
        ChangeSession.query.order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc()).limit(6).all()
    )
    serialized_systems.sort(
        key=lambda item: (STATUS_PRIORITY.get(item["monitor_status"]["code"], 9), item["id"])
    )

    return jsonify({
        "counts": {
            "total_systems": len(systems),
            "enabled_systems": enabled_count,
            "normal_systems": status_counts["normal"],
            "changed_systems": len(active_session_system_ids),
            "unauthorized_systems": len(unresolved_unauthorized_systems),
            "failed_systems": status_counts["failed"],
            "open_alerts": open_alert_count,
            "total_servers": db.session.query(func.count(Server.id)).scalar(),
        },
        "latest_scan_at": iso(latest_scan_at),
        "latest_change_at": iso(latest_change_at),
        "trend": [
            {
                "date": key,
                "changes": changes_by_day[key],
                "unauthorized": unauthorized_by_day[key],
            }
            for key in day_keys
        ],
        "systems": serialized_systems,
        "recent_alerts": [alert_to_dict(item) for item in recent_alerts],
        "recent_sessions": [session_to_dict(item) for item in recent_sessions],
        "channels": channel_configuration(),
    })