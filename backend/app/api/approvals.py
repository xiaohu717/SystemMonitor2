import re
import uuid

from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from ..constants import CHANGE_TYPES
from ..extensions import db
from ..models import ApprovedChange, MonitoredSystem
from ..serializers import approval_to_dict
from ..services.analysis import normalize_relative_path, reassess_system_events
from ..utils import ApiError, paginate, parse_datetime, utcnow

bp = Blueprint("approvals", __name__)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _get_approval(approval_id):
    approval = db.session.get(ApprovedChange, approval_id)
    if not approval:
        raise ApiError("批准记录不存在", 404)
    return approval


def _expire_stale():
    changed = ApprovedChange.query.filter(
        ApprovedChange.status == "active",
        ApprovedChange.expires_at.is_not(None),
        ApprovedChange.expires_at < utcnow(),
    ).update({ApprovedChange.status: "expired"}, synchronize_session=False)
    if changed:
        db.session.commit()


def _normalize_hash(item, key, label):
    if key not in item:
        return False, None
    value = item.get(key)
    if value in (None, ""):
        return True, None
    text = str(value).strip().lower()
    if not SHA256_RE.match(text):
        raise ApiError(f"{label}必须为 64 位 SHA256 十六进制字符串")
    return True, text


def _normalize_expected(raw):
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ApiError("预期变更格式不正确")
    normalized = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ApiError(f"第 {index + 1} 条预期变更格式不正确")
        try:
            path = normalize_relative_path(item.get("path"), f"第 {index + 1} 条预期变更路径")
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        entry = {"path": path}
        change_type = str(item.get("change_type") or "").strip()
        if change_type:
            if change_type not in CHANGE_TYPES:
                raise ApiError(f"第 {index + 1} 条预期变更类型不正确")
            entry["change_type"] = change_type
        for key, label in (("before_sha256", "变更前 Hash"), ("after_sha256", "变更后 Hash")):
            present, value = _normalize_hash(item, key, f"第 {index + 1} 条{label}")
            if present and value is not None:
                entry[key] = value
            elif present and value is None and key in item and item.get(key) is None:
                # Explicit null expresses "no file before/after", e.g. added/deleted.
                entry[key] = None
        normalized.append(entry)
    return normalized


def _validate_approval(approval, payload, creating=False):
    if "system_id" in payload or creating:
        try:
            system_id = int(payload.get("system_id"))
        except (TypeError, ValueError) as exc:
            raise ApiError("请选择业务系统") from exc
        system = db.session.get(MonitoredSystem, system_id)
        if not system:
            raise ApiError("业务系统不存在", 404)
        approval.system = system
    if approval.system is not None:
        # 批准记录直接使用业务系统当前配置的检测路径，不再要求人工填写相对路径。
        approval.deployment_path = approval.system.deployment_path
    if "title" in payload or creating:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ApiError("批准标题不能为空")
        approval.title = title[:240]
    if "ticket_no" in payload or creating:
        ticket_no = str(payload.get("ticket_no") or "").strip()
        if not ticket_no:
            raise ApiError("变更工单号不能为空")
        approval.ticket_no = ticket_no[:120]
    if "approved_by" in payload or creating:
        approved_by = str(payload.get("approved_by") or "").strip()
        if not approved_by:
            raise ApiError("审批人不能为空")
        approval.approved_by = approved_by[:120]
    if "description" in payload:
        approval.description = str(payload.get("description") or "").strip() or None
    if "expected_changes" in payload or creating:
        approval.expected_changes = _normalize_expected(payload.get("expected_changes"))
    if "starts_at" in payload or creating:
        try:
            approval.starts_at = parse_datetime(payload.get("starts_at"), "生效时间") or utcnow()
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
    if "expires_at" in payload:
        try:
            approval.expires_at = parse_datetime(payload.get("expires_at"), "失效时间")
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
    if "status" in payload or creating:
        status = str(payload.get("status") or "active").strip()
        if status not in ("active", "expired", "revoked"):
            raise ApiError("批准状态不正确")
        approval.status = status
    if approval.starts_at and approval.expires_at and approval.expires_at <= approval.starts_at:
        raise ApiError("失效时间必须晚于生效时间")


@bp.get("")
def list_approvals():
    _expire_stale()
    query = ApprovedChange.query
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(ApprovedChange.system_id == system_id)
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter(ApprovedChange.status == status)
    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                ApprovedChange.approval_code.ilike(pattern),
                ApprovedChange.ticket_no.ilike(pattern),
                ApprovedChange.title.ilike(pattern),
            )
        )
    query = query.order_by(ApprovedChange.starts_at.desc(), ApprovedChange.id.desc())
    items, meta = paginate(query, default_per_page=20)
    return jsonify({"items": [approval_to_dict(item) for item in items], "meta": meta})


@bp.post("")
def create_approval():
    payload = request.get_json(silent=True) or {}
    approval = ApprovedChange(approval_code=f"TMP-{uuid.uuid4().hex}")
    _validate_approval(approval, payload, creating=True)
    db.session.add(approval)
    db.session.flush()
    approval.approval_code = f"APR{approval.id:04d}"
    db.session.flush()
    updated_sessions = []
    if approval.status == "active":
        updated_sessions = reassess_system_events(approval.system, approval.starts_at, approval.expires_at)
    db.session.commit()
    return jsonify({
        "approval": approval_to_dict(approval),
        "reassessed_sessions": len(updated_sessions),
        "message": f"批准记录创建成功，已重新评估 {len(updated_sessions)} 个变更会话",
    }), 201


@bp.get("/<int:approval_id>")
def get_approval(approval_id):
    return jsonify({"approval": approval_to_dict(_get_approval(approval_id))})


@bp.put("/<int:approval_id>")
def update_approval(approval_id):
    approval = _get_approval(approval_id)
    payload = request.get_json(silent=True) or {}
    previous_system = approval.system
    _validate_approval(approval, payload, creating=False)
    db.session.flush()
    updated_sessions = []
    if approval.status == "active":
        updated_sessions.extend(reassess_system_events(approval.system, approval.starts_at, approval.expires_at))
        if previous_system and previous_system.id != approval.system_id:
            updated_sessions.extend(reassess_system_events(previous_system, approval.starts_at, approval.expires_at))
    db.session.commit()
    return jsonify({
        "approval": approval_to_dict(approval),
        "reassessed_sessions": len({item.id for item in updated_sessions}),
        "message": "批准记录更新成功",
    })


@bp.delete("/<int:approval_id>")
def revoke_approval(approval_id):
    approval = _get_approval(approval_id)
    approval.status = "revoked"
    db.session.commit()
    return jsonify({"approval": approval_to_dict(approval), "message": "批准记录已撤销，后续变更不再匹配该记录"})