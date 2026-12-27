import json

from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from ..extensions import db
from ..models import AuditLog
from ..utils import ApiError, iso, paginate

bp = Blueprint("logs", __name__)

LEVELS = {"info", "warning", "error"}
METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH"}
STATUS_GROUPS = {"success", "client_error", "server_error"}


def _get_log(log_id):
    log = db.session.get(AuditLog, log_id)
    if not log:
        raise ApiError("操作日志不存在", 404)
    return log


def log_to_dict(log, detail=False):
    code_location = None
    if log.code_file:
        code_location = f"{log.code_file}:{log.code_line}" if log.code_line else log.code_file
    data = {
        "id": log.id,
        "request_id": log.request_id,
        "created_at": iso(log.created_at),
        "level": log.level,
        "module": log.module,
        "action": log.action,
        "method": log.method,
        "path": log.path,
        "endpoint": log.endpoint,
        "status_code": log.status_code,
        "duration_ms": log.duration_ms,
        "client_ip": log.client_ip,
        "user_agent": log.user_agent,
        "entity_id": log.entity_id,
        "message": log.message,
        "code_file": log.code_file,
        "code_function": log.code_function,
        "code_line": log.code_line,
        "code_location": code_location,
        "error_message": log.error_message,
    }
    if detail:
        response_payload = log.response_payload
        operation_trace = []
        if response_payload:
            try:
                parsed = json.loads(response_payload)
            except Exception:
                parsed = None
            if isinstance(parsed, dict) and isinstance(parsed.get("operation_trace"), list):
                operation_trace = parsed["operation_trace"]
                response_body = parsed.get("response")
                response_payload = (
                    json.dumps(response_body, ensure_ascii=False, indent=2)
                    if response_body is not None else None
                )
        data.update({
            "request_payload": log.request_payload,
            "response_payload": response_payload,
            "operation_trace": operation_trace,
            "traceback": log.traceback,
        })
    return data


@bp.get("")
def list_logs():
    query = AuditLog.query.filter(AuditLog.action != "agent.agent_heartbeat")
    include_reads = (request.args.get("include_reads") or "").strip().lower() in ("1", "true", "yes")
    if not include_reads:
        query = query.filter(AuditLog.method != "GET")

    level = (request.args.get("level") or "").strip().lower()
    if level:
        if level not in LEVELS:
            raise ApiError("日志级别不正确")
        query = query.filter(AuditLog.level == level)

    method = (request.args.get("method") or "").strip().upper()
    if method:
        if method not in METHODS:
            raise ApiError("请求方法不正确")
        query = query.filter(AuditLog.method == method)

    module = (request.args.get("module") or "").strip()
    if module:
        query = query.filter(AuditLog.module == module)

    status_group = (request.args.get("status_group") or "").strip().lower()
    if status_group:
        if status_group not in STATUS_GROUPS:
            raise ApiError("状态分组不正确")
        if status_group == "success":
            query = query.filter(AuditLog.status_code >= 200, AuditLog.status_code < 400)
        elif status_group == "client_error":
            query = query.filter(AuditLog.status_code >= 400, AuditLog.status_code < 500)
        else:
            query = query.filter(AuditLog.status_code >= 500)

    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(
            AuditLog.action.ilike(pattern),
            AuditLog.path.ilike(pattern),
            AuditLog.endpoint.ilike(pattern),
            AuditLog.message.ilike(pattern),
            AuditLog.code_file.ilike(pattern),
            AuditLog.code_function.ilike(pattern),
            AuditLog.error_message.ilike(pattern),
            AuditLog.request_id.ilike(pattern),
        ))

    query = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    items, meta = paginate(query, default_per_page=20)
    modules = [row[0] for row in db.session.query(AuditLog.module).distinct().order_by(AuditLog.module).all()]
    return jsonify({
        "items": [log_to_dict(item) for item in items],
        "meta": meta,
        "modules": modules,
    })


@bp.get("/operation/<string:request_id>")
def get_operation_progress(request_id):
    """Return one install operation's current trace for live polling."""
    log = (
        AuditLog.query.filter_by(request_id=request_id)
        .order_by(AuditLog.id.desc())
        .first()
    )
    if not log:
        return jsonify({
            "operation": {
                "request_id": request_id,
                "status": "pending",
                "level": "info",
                "message": "等待服务端接收安装任务…",
                "duration_ms": None,
                "steps": [],
            }
        })
    detail = log_to_dict(log, detail=True)
    if log.status_code == 202:
        status = "in_progress"
    elif log.status_code >= 400:
        status = "failed"
    else:
        status = "completed"
    return jsonify({
        "operation": {
            "request_id": log.request_id,
            "status": status,
            "level": log.level,
            "message": log.message,
            "duration_ms": log.duration_ms,
            "steps": detail.get("operation_trace") or [],
        }
    })


@bp.get("/<int:log_id>")
def get_log(log_id):
    return jsonify({"log": log_to_dict(_get_log(log_id), detail=True)})

@bp.delete("/<int:log_id>")
def delete_log(log_id):
    log = _get_log(log_id)
    db.session.delete(log)
    db.session.commit()
    return jsonify({"message": "操作日志删除成功"})


@bp.delete("")
def clear_logs():
    count = AuditLog.query.delete(synchronize_session=False)
    db.session.commit()
    return jsonify({"message": "全部操作日志已清空", "count": count})

