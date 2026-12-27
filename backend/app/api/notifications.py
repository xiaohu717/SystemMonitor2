from flask import Blueprint, jsonify, request

from ..constants import NOTIFICATION_CHANNELS, NOTIFICATION_STATUSES
from ..extensions import db
from ..models import Notification
from ..serializers import notification_to_dict
from ..services.notifications import notification_channels, send_test_notification
from ..utils import ApiError, paginate, parse_datetime

bp = Blueprint("notifications", __name__)


@bp.get("/channels")
def channels():
    config = notification_channels()
    return jsonify({
        "channels": config,
        "email_configured": config["email"]["configured"],
        "teams_configured": config["teams"]["configured"],
    })


@bp.get("")
def list_notifications():
    query = Notification.query
    channel = (request.args.get("channel") or "").strip()
    if channel:
        query = query.filter(Notification.channel == channel)
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter(Notification.status == status)
    alert_id = request.args.get("alert_id", type=int)
    if alert_id:
        query = query.filter(Notification.alert_id == alert_id)
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(Notification.system_id == system_id)
    try:
        from_time = parse_datetime(request.args.get("from"), "开始时间")
        to_time = parse_datetime(request.args.get("to"), "结束时间")
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    if from_time:
        query = query.filter(Notification.created_at >= from_time)
    if to_time:
        query = query.filter(Notification.created_at <= to_time)
    query = query.order_by(Notification.created_at.desc(), Notification.id.desc())
    items, meta = paginate(query, default_per_page=20)
    return jsonify({"items": [notification_to_dict(item) for item in items], "meta": meta})


@bp.post("/test")
def test_notification():
    payload = request.get_json(silent=True) or {}
    channel = str(payload.get("channel") or "").strip()
    if channel not in NOTIFICATION_CHANNELS:
        raise ApiError("通知渠道仅支持 email 或 teams")
    recipient = str(payload.get("recipient") or "").strip() or None
    try:
        record = send_test_notification(channel, recipient)
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    db.session.commit()
    return jsonify({
        "notification": notification_to_dict(record),
        "message": "测试通知已执行，请查看通知记录中的发送结果",
    })