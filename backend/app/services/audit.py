import inspect
import json
import re
import time
import traceback
import uuid
from pathlib import Path

from flask import current_app, g, has_app_context, has_request_context, request

from ..extensions import db
from ..models import AuditLog
from ..utils import iso, utcnow


MAX_PAYLOAD_CHARS = 50000
MAX_LIST_ITEMS = 50
MAX_VALUE_CHARS = 2000
EXCLUDED_PATHS = ("/api/health", "/api/logs", "/api/agent/heartbeat")
SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|passphrase|private[_-]?key|token|secret|credential|authorization|cookie)",
    re.IGNORECASE,
)
TOKEN_VALUE_RE = re.compile(r"smk_[A-Za-z0-9_-]+")
OPERATION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _truncate(value, limit):
    text = str(value or "")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... (truncated)"


def _sanitize_value(value, key=None, depth=0):
    if key and SENSITIVE_KEY_RE.search(str(key)):
        return "***"
    if depth > 8:
        return "***"
    if isinstance(value, dict):
        result = {}
        for item_key, item_value in value.items():
            lower_key = str(item_key).lower()
            if lower_key == "files" and isinstance(item_value, list):
                result[item_key] = {
                    "count": len(item_value),
                    "sample": _sanitize_value(item_value[:3], item_key, depth + 1),
                }
            else:
                result[item_key] = _sanitize_value(item_value, str(item_key), depth + 1)
        return result
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        sanitized = [_sanitize_value(item, key, depth + 1) for item in items[:MAX_LIST_ITEMS]]
        if len(items) > MAX_LIST_ITEMS:
            sanitized.append(f"... {len(items) - MAX_LIST_ITEMS} more items")
        return sanitized
    if isinstance(value, str):
        text = TOKEN_VALUE_RE.sub("smk_***", value)
        return text if len(text) <= MAX_VALUE_CHARS else text[:MAX_VALUE_CHARS] + "... (truncated)"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _truncate(value, MAX_VALUE_CHARS)


def _to_json_text(value):
    if value is None:
        return None
    try:
        text = json.dumps(value, ensure_ascii=False, default=str, indent=2)
    except Exception:
        text = str(value)
    return _truncate(text, MAX_PAYLOAD_CHARS)


def _capture_request_payload():
    payload = None
    if request.is_json:
        payload = request.get_json(silent=True)
        if payload is None:
            raw = request.get_data(cache=True, as_text=True)
            payload = {"raw": raw[:1000]} if raw else None
    elif request.form:
        payload = request.form.to_dict(flat=False)
    query = request.args.to_dict(flat=False)
    if query:
        if isinstance(payload, dict):
            payload = {"query": query, "body": payload}
        elif payload is None:
            payload = {"query": query}
    return _to_json_text(_sanitize_value(payload))


def _capture_response_payload(response):
    if response.is_json and not response.direct_passthrough:
        payload = response.get_json(silent=True)
        return _to_json_text(_sanitize_value(payload))
    content_type = response.mimetype or "application/octet-stream"
    size = response.calculate_content_length()
    if size is None:
        try:
            size = len(response.get_data())
        except Exception:
            size = None
    return _to_json_text({"content_type": content_type, "size": size})


def _response_message(response):
    if response.is_json and not response.direct_passthrough:
        payload = response.get_json(silent=True)
        if isinstance(payload, dict) and payload.get("message"):
            return str(payload["message"])[:2000]
    return response.status


def _project_root():
    # current_app.root_path = <project>/backend/app
    return Path(current_app.root_path).resolve().parents[1]


def _code_location(endpoint):
    if not endpoint:
        return None, None, None
    view = current_app.view_functions.get(endpoint)
    if view is None:
        return None, None, None
    target = inspect.unwrap(view)
    source = inspect.getsourcefile(target) or inspect.getfile(target)
    if not source:
        return None, getattr(target, "__name__", None), None
    path = Path(source).resolve()
    try:
        code_file = path.relative_to(_project_root()).as_posix()
    except ValueError:
        code_file = path.as_posix()
    code_line = getattr(getattr(target, "__code__", None), "co_firstlineno", None)
    if code_line is None:
        try:
            code_line = inspect.getsourcelines(target)[1]
        except (OSError, TypeError):
            pass
    return code_file, getattr(target, "__name__", endpoint), code_line


def _entity_id(view_args):
    for key in ("system_id", "server_id", "rule_id", "approval_id", "alert_id", "session_id"):
        value = (view_args or {}).get(key)
        if isinstance(value, int):
            return value
    for value in (view_args or {}).values():
        if isinstance(value, int):
            return value
    return None


def _module_name(endpoint):
    if endpoint and "." in endpoint:
        return endpoint.split(".", 1)[0]
    if endpoint:
        return endpoint
    return "api"


def _should_audit():
    if request.method in ("OPTIONS", "HEAD"):
        return False
    return not any(request.path.startswith(prefix) for prefix in EXCLUDED_PATHS)


def set_audit_exception(error):
    g.audit_exception = error
    g.audit_traceback = _truncate(
        "".join(traceback.format_exception(type(error), error, error.__traceback__)),
        30000,
    )


def _request_client_ip():
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return forwarded or request.remote_addr or ""


def _persist_live_operation_trace(trace, level, message):
    """Persist the in-flight trace so the UI can show install progress before the request ends."""
    if not has_request_context() or not getattr(g, "audit_started_at", None):
        return
    request_id = getattr(g, "audit_request_id", None)
    if not request_id:
        return
    try:
        endpoint = request.endpoint
        code_file, code_function, code_line = _code_location(endpoint)
        record = (
            AuditLog.query.filter_by(request_id=request_id)
            .order_by(AuditLog.id.desc())
            .first()
        )
        if record is None:
            record = AuditLog(request_id=request_id, created_at=utcnow())
            db.session.add(record)
        record.level = level if level in ("info", "warning", "error") else "info"
        record.module = getattr(g, "audit_module_override", None) or _module_name(endpoint)
        record.action = getattr(g, "audit_action_override", None) or endpoint or f"{request.method} {request.path}"
        record.method = request.method
        record.path = request.path[:1000]
        record.endpoint = endpoint
        record.status_code = 202
        record.duration_ms = int((time.perf_counter() - g.audit_started_at) * 1000)
        record.client_ip = _request_client_ip()[:64]
        record.user_agent = (request.headers.get("User-Agent") or "")[:500]
        record.entity_id = _entity_id(request.view_args)
        record.message = _truncate(TOKEN_VALUE_RE.sub("smk_***", str(message or "")), 12000)
        record.request_payload = getattr(g, "audit_request_payload", None)
        record.response_payload = _to_json_text({
            "response": {"status": "in_progress"},
            "operation_trace": trace,
        })
        record.code_file = code_file
        record.code_function = code_function
        record.code_line = code_line
        record.error_message = None
        db.session.commit()
    except Exception:
        db.session.rollback()
        if has_app_context():
            current_app.logger.exception("写入安装实时进度失败")


def persist_audit_log(response):
    if not getattr(g, "audit_started_at", None):
        return
    endpoint = request.endpoint
    code_file, code_function, code_line = _code_location(endpoint)
    duration_ms = int((time.perf_counter() - g.audit_started_at) * 1000)
    status_code = int(response.status_code)
    exception = getattr(g, "audit_exception", None)
    if status_code >= 500:
        level = "error"
    elif status_code >= 400:
        level = "warning"
    else:
        level = "info"
    request_id = getattr(g, "audit_request_id", None) or uuid.uuid4().hex
    client_ip = _request_client_ip()
    trace_text = getattr(g, "audit_traceback", None)
    if exception is not None and not trace_text:
        trace_text = _truncate(str(exception), 30000)
    error_message = traceback.format_exception_only(type(exception), exception)[-1].strip() if exception else None
    if not error_message and status_code >= 400:
        error_message = _response_message(response)
    trace = getattr(g, "audit_trace", None) or []
    message = getattr(g, "audit_message_override", None) or f"{request.method} {request.path} -> {status_code} ({duration_ms} ms)"
    response_payload = _capture_response_payload(response)
    if trace:
        try:
            response_body = json.loads(response_payload) if response_payload else None
        except Exception:
            response_body = response_payload
        response_payload = _to_json_text({"response": response_body, "operation_trace": trace})
    record = (
        AuditLog.query.filter_by(request_id=request_id)
        .order_by(AuditLog.id.desc())
        .first()
    )
    if record is None:
        record = AuditLog(request_id=request_id, created_at=utcnow())
        db.session.add(record)
    record.level = level
    record.module = getattr(g, "audit_module_override", None) or _module_name(endpoint)
    record.action = getattr(g, "audit_action_override", None) or endpoint or f"{request.method} {request.path}"
    record.method = request.method
    record.path = request.path[:1000]
    record.endpoint = endpoint
    record.status_code = status_code
    record.duration_ms = duration_ms
    record.client_ip = client_ip[:64]
    record.user_agent = (request.headers.get("User-Agent") or "")[:500]
    record.entity_id = _entity_id(request.view_args)
    record.message = message
    record.request_payload = g.audit_request_payload
    record.response_payload = response_payload
    record.code_file = code_file
    record.code_function = code_function
    record.code_line = code_line
    record.error_message = _truncate(error_message, 4000) if error_message else None
    record.traceback = trace_text
    db.session.commit()


def record_audit_event(
    level,
    module,
    action,
    message,
    *,
    request_payload=None,
    response_payload=None,
    status_code=200,
    entity_id=None,
    error_message=None,
    traceback_text=None,
    duration_ms=None,
    method=None,
    path=None,
    endpoint=None,
    commit=True,
):
    """Append a business step to the current request trace.

    During an HTTP request every step is merged into the single request log.
    Outside a request (for example a direct service call), one standalone log
    record is created so the event is not lost.
    """
    frame = inspect.currentframe()
    caller = frame.f_back if frame else None
    code_file = code_function = code_line = None
    if caller is not None:
        source = Path(caller.f_code.co_filename).resolve()
        if has_app_context():
            try:
                code_file = source.relative_to(_project_root()).as_posix()
            except ValueError:
                code_file = source.as_posix()
        else:
            code_file = source.as_posix()
        code_function = caller.f_code.co_name
        code_line = caller.f_lineno

    clean_message = _truncate(TOKEN_VALUE_RE.sub("smk_***", str(message or "")), 12000)
    clean_request = _sanitize_value(request_payload) if request_payload is not None else None
    clean_response = _sanitize_value(response_payload) if response_payload is not None else None
    clean_error = _truncate(TOKEN_VALUE_RE.sub("smk_***", str(error_message)), 8000) if error_message else None
    clean_traceback = _truncate(TOKEN_VALUE_RE.sub("smk_***", str(traceback_text)), 40000) if traceback_text else None

    if has_request_context():
        trace = getattr(g, "audit_trace", None)
        if trace is None:
            trace = []
            g.audit_trace = trace
        trace.append({
            "sequence": len(trace) + 1,
            "time": iso(utcnow()),
            "level": level if level in ("info", "warning", "error") else "info",
            "action": action,
            "message": clean_message,
            "status_code": int(status_code),
            "duration_ms": duration_ms,
            "request": clean_request,
            "response": clean_response,
            "error_message": clean_error,
            "traceback": clean_traceback,
            "code_file": code_file,
            "code_function": code_function,
            "code_line": code_line,
            "code_location": f"{code_file}:{code_line}" if code_file and code_line else code_file,
        })
        if module == "install":
            g.audit_module_override = "install"
            g.audit_action_override = "install.deploy_agent"
            if action == "install.result":
                g.audit_message_override = clean_message
            _persist_live_operation_trace(trace, trace[-1]["level"], clean_message)
        return None

    record = AuditLog(
        request_id=uuid.uuid4().hex,
        created_at=utcnow(),
        level=level if level in ("info", "warning", "error") else "info",
        module=module,
        action=action,
        method=method or "SYSTEM",
        path=str(path or f"/internal/{module}/{action}")[:1000],
        endpoint=endpoint or f"{module}.{action}",
        status_code=int(status_code),
        duration_ms=duration_ms,
        client_ip="",
        user_agent="",
        entity_id=entity_id,
        message=clean_message,
        request_payload=_to_json_text(clean_request),
        response_payload=_to_json_text(clean_response),
        code_file=code_file,
        code_function=code_function,
        code_line=code_line,
        error_message=clean_error,
        traceback=clean_traceback,
    )
    try:
        db.session.add(record)
        if commit:
            db.session.commit()
        else:
            db.session.flush()
    except Exception:
        if commit:
            db.session.rollback()
        if has_app_context():
            current_app.logger.exception("写入业务步骤日志失败：%s", action)
    return record


def register_audit_hooks(app):
    @app.before_request
    def _audit_before_request():
        if not _should_audit():
            return None
        g.audit_started_at = time.perf_counter()
        provided_id = (request.headers.get("X-Operation-ID") or "").strip()
        g.audit_request_id = provided_id if OPERATION_ID_RE.match(provided_id) else uuid.uuid4().hex
        g.audit_request_payload = _capture_request_payload()
        return None

    @app.after_request
    def _audit_after_request(response):
        request_id = getattr(g, "audit_request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        try:
            persist_audit_log(response)
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
            app.logger.exception("写入操作日志失败：%s %s", request.method, request.path)
        return response
