from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from ..constants import ALERT_STATUSES, ALERT_TYPES
from ..extensions import db
from ..models import Alert, MonitoredSystem
from ..serializers import alert_to_dict, notification_to_dict
from ..services.notifications import notify_alert
from ..utils import ApiError, paginate, utcnow

bp = Blueprint("alerts", __name__)


def _get_alert(alert_id):
    alert = db.session.get(Alert, alert_id)
    if not alert:
        raise ApiError("告警不存在", 404)
    return alert


@bp.get("")
def list_alerts():
    query = Alert.query.join(MonitoredSystem)
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter(Alert.status == status)
    alert_type = (request.args.get("alert_type") or "").strip()
    if alert_type:
        query = query.filter(Alert.alert_type == alert_type)
    severity = (request.args.get("severity") or "").strip()
    if severity:
        query = query.filter(Alert.severity == severity)
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(Alert.system_id == system_id)
    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Alert.alert_code.ilike(pattern), Alert.title.ilike(pattern), Alert.message.ilike(pattern)))
    query = query.order_by(Alert.status.asc(), Alert.created_at.desc(), Alert.id.desc())
    items, meta = paginate(query, default_per_page=20)
    return jsonify({"items": [alert_to_dict(item) for item in items], "meta": meta})


@bp.get("/<int:alert_id>")
def get_alert(alert_id):
    alert = _get_alert(alert_id)
    return jsonify({"alert": alert_to_dict(alert, include_notifications=True)})


@bp.post("/<int:alert_id>/acknowledge")
def acknowledge_alert(alert_id):
    alert = _get_alert(alert_id)
    if alert.status == "resolved":
        raise ApiError("已解决的告警不能再次确认", 409)
    payload = request.get_json(silent=True) or {}
    alert.status = "acknowledged"
    alert.acknowledged_at = alert.acknowledged_at or utcnow()
    alert.handled_by = str(payload.get("handled_by") or alert.handled_by or "值班人员").strip()[:120]
    alert.handle_note = str(payload.get("note") or "").strip() or alert.handle_note
    db.session.commit()
    return jsonify({"alert": alert_to_dict(alert), "message": "告警已确认"})


@bp.post("/<int:alert_id>/resolve")
def resolve_alert(alert_id):
    alert = _get_alert(alert_id)
    payload = request.get_json(silent=True) or {}
    clock = utcnow()
    alert.status = "resolved"
    alert.acknowledged_at = alert.acknowledged_at or clock
    alert.resolved_at = clock
    alert.handled_by = str(payload.get("handled_by") or alert.handled_by or "值班人员").strip()[:120]
    alert.handle_note = str(payload.get("note") or "").strip() or alert.handle_note
    db.session.commit()
    return jsonify({"alert": alert_to_dict(alert), "message": "告警已标记为解决"})


@bp.post("/<int:alert_id>/notify")
def resend_notification(alert_id):
    alert = _get_alert(alert_id)
    records = notify_alert(alert)
    db.session.commit()
    return jsonify({
        "alert": alert_to_dict(alert, include_notifications=True),
        "notifications": [notification_to_dict(item) for item in records],
        "message": "已重新执行通知发送，并生成通知记录",
    })