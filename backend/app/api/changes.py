from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from ..extensions import db
from ..models import Alert, ChangeEvent, ChangeSession, MonitoredSystem, Notification
from ..serializers import event_to_dict, session_to_dict
from ..utils import ApiError, paginate, parse_datetime

bp = Blueprint("changes", __name__)


def _parse_range():
    try:
        from_time = parse_datetime(request.args.get("from"), "开始时间")
        to_time = parse_datetime(request.args.get("to"), "结束时间")
    except ValueError as exc:
        raise ApiError(str(exc)) from exc
    if from_time and to_time and from_time > to_time:
        raise ApiError("开始时间不能晚于结束时间")
    return from_time, to_time


@bp.get("/change-sessions")
def list_sessions():
    query = ChangeSession.query.join(MonitoredSystem)
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(ChangeSession.system_id == system_id)
    server_id = request.args.get("server_id", type=int)
    if server_id:
        query = query.filter(MonitoredSystem.server_id == server_id)
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter(ChangeSession.status == status)
    authorization_status = (request.args.get("authorization_status") or "").strip()
    if authorization_status:
        query = query.filter(ChangeSession.authorization_status == authorization_status)
    from_time, to_time = _parse_range()
    if from_time:
        query = query.filter(ChangeSession.last_change_at >= from_time)
    if to_time:
        query = query.filter(ChangeSession.started_at <= to_time)
    query = query.order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc())
    items, meta = paginate(query, default_per_page=20)
    return jsonify({"items": [session_to_dict(item) for item in items], "meta": meta})


@bp.get("/change-sessions/<int:session_id>")
def get_session(session_id):
    session = db.session.get(ChangeSession, session_id)
    if not session:
        raise ApiError("变更会话不存在", 404)
    return jsonify({"session": session_to_dict(session, include_events=True)})


@bp.delete("/change-sessions/<int:session_id>")
def delete_session(session_id):
    session = db.session.get(ChangeSession, session_id)
    if not session:
        raise ApiError("变更会话不存在", 404)
    session_code = session.session_code
    alert_ids = [
        row[0]
        for row in db.session.query(Alert.id).filter(Alert.session_id == session_id).all()
    ]
    deleted_notifications = 0
    deleted_alerts = 0
    if alert_ids:
        deleted_notifications = (
            Notification.query.filter(Notification.alert_id.in_(alert_ids))
            .delete(synchronize_session=False)
        )
        deleted_alerts = (
            Alert.query.filter(Alert.id.in_(alert_ids))
            .delete(synchronize_session=False)
        )
    deleted_events = (
        ChangeEvent.query.filter(ChangeEvent.session_id == session_id)
        .delete(synchronize_session=False)
    )
    db.session.delete(session)
    db.session.commit()
    return jsonify({
        "message": "变更历史删除成功",
        "deleted": {
            "session_id": session_id,
            "session_code": session_code,
            "change_events": deleted_events,
            "alerts": deleted_alerts,
            "notifications": deleted_notifications,
        },
    })


@bp.get("/change-events")
def list_events():
    query = ChangeEvent.query.join(MonitoredSystem)
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(ChangeEvent.system_id == system_id)
    server_id = request.args.get("server_id", type=int)
    if server_id:
        query = query.filter(MonitoredSystem.server_id == server_id)
    change_type = (request.args.get("change_type") or "").strip()
    if change_type:
        query = query.filter(ChangeEvent.change_type == change_type)
    authorization_status = (request.args.get("authorization_status") or "").strip()
    if authorization_status:
        query = query.filter(ChangeEvent.authorization_status == authorization_status)
    from_time, to_time = _parse_range()
    if from_time:
        query = query.filter(ChangeEvent.detected_at >= from_time)
    if to_time:
        query = query.filter(ChangeEvent.detected_at <= to_time)
    query = query.order_by(ChangeEvent.detected_at.desc(), ChangeEvent.id.desc())
    items, meta = paginate(query, default_per_page=30)
    return jsonify({"items": [event_to_dict(item) for item in items], "meta": meta})