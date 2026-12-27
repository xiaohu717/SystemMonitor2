from flask import Blueprint, jsonify, request

from ..extensions import db
from ..models import LanguageRule, MonitoredSystem
from ..services.language_rules import (
    apply_language_rule_to_matching_systems,
    ensure_default_language_rules,
    slugify_language_key,
    systems_for_language_rule,
)
from ..utils import ApiError, iso, paginate

bp = Blueprint("language_rules", __name__)


def _get_language_rule(rule_id):
    rule = db.session.get(LanguageRule, rule_id)
    if not rule:
        raise ApiError("开发语言规则不存在", 404)
    return rule


def _clean_patterns(value, field_name):
    if not isinstance(value, list):
        raise ApiError(f"{field_name}必须为字符串数组")
    cleaned = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in cleaned:
            if len(text) > 300:
                raise ApiError(f"{field_name}中的规则长度不能超过 300 个字符")
            cleaned.append(text)
    return cleaned


def _serialize(rule, systems):
    targets = systems_for_language_rule(rule, systems)
    return {
        "id": rule.id,
        "language_key": rule.language_key,
        "name": rule.name,
        "description": rule.description,
        "include_patterns": rule.include_patterns or [],
        "exclude_patterns": rule.exclude_patterns or [],
        "interval_seconds": rule.interval_seconds,
        "stable_checks": rule.stable_checks,
        "session_window_minutes": rule.session_window_minutes,
        "builtin": bool(rule.builtin),
        "systems_count": len(targets),
        "system_names": [item.name for item in targets],
        "created_at": iso(rule.created_at),
        "updated_at": iso(rule.updated_at),
    }


def _validate_number(payload, key, label, minimum, maximum, default=None):
    if key not in payload:
        return default
    try:
        value = int(payload.get(key))
    except (TypeError, ValueError) as exc:
        raise ApiError(f"{label}必须为整数") from exc
    if value < minimum or value > maximum:
        raise ApiError(f"{label}范围为 {minimum}-{maximum}")
    return value


@bp.get("")
def list_language_rules():
    ensure_default_language_rules()
    rules = LanguageRule.query.order_by(LanguageRule.id.asc()).all()
    systems = MonitoredSystem.query.order_by(MonitoredSystem.id.asc()).all()
    items, meta = paginate(LanguageRule.query.order_by(LanguageRule.id.asc()), default_per_page=50)
    return jsonify({
        "items": [_serialize(item, systems) for item in items],
        "meta": meta,
    })


@bp.post("")
def create_language_rule():
    payload = request.get_json(silent=True) or {}
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ApiError("开发语言名称不能为空")
    language_key = slugify_language_key(payload.get("language_key") or name)
    if len(language_key) > 80:
        raise ApiError("开发语言标识长度不能超过 80 个字符")
    if LanguageRule.query.filter_by(language_key=language_key).first():
        raise ApiError("该开发语言规则已存在", 409)
    include_patterns = _clean_patterns(payload.get("include_patterns") or [], "包含文件类型")
    if not include_patterns:
        raise ApiError("至少配置一个需要监控的文件类型")
    exclude_patterns = _clean_patterns(payload.get("exclude_patterns") or [], "排除目录")
    rule = LanguageRule(
        language_key=language_key,
        name=name[:120],
        description=str(payload.get("description") or "").strip() or None,
        include_patterns=include_patterns,
        exclude_patterns=exclude_patterns,
        interval_seconds=_validate_number(payload, "interval_seconds", "检测间隔", 10, 86400, 300),
        stable_checks=_validate_number(payload, "stable_checks", "稳定判定次数", 1, 20, 3),
        session_window_minutes=_validate_number(payload, "session_window_minutes", "变更会话窗口", 1, 1440, 30),
        builtin=False,
    )
    db.session.add(rule)
    db.session.flush()
    applied = 0
    if payload.get("apply_to_systems"):
        applied = apply_language_rule_to_matching_systems(rule)
    db.session.commit()
    systems = MonitoredSystem.query.order_by(MonitoredSystem.id.asc()).all()
    message = "开发语言规则创建成功"
    if applied:
        message = f"开发语言规则创建成功，并已同步应用到 {applied} 个业务系统"
    return jsonify({"rule": _serialize(rule, systems), "applied_systems": applied, "message": message}), 201


@bp.put("/<int:rule_id>")
def update_language_rule(rule_id):
    rule = _get_language_rule(rule_id)
    payload = request.get_json(silent=True) or {}
    if "name" in payload:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ApiError("开发语言名称不能为空")
        rule.name = name[:120]
    if "description" in payload:
        rule.description = str(payload.get("description") or "").strip() or None
    if "include_patterns" in payload:
        patterns = _clean_patterns(payload.get("include_patterns"), "包含文件类型")
        if not patterns:
            raise ApiError("至少配置一个需要监控的文件类型")
        rule.include_patterns = patterns
    if "exclude_patterns" in payload:
        rule.exclude_patterns = _clean_patterns(payload.get("exclude_patterns"), "排除目录")
    if "interval_seconds" in payload:
        rule.interval_seconds = _validate_number(payload, "interval_seconds", "检测间隔", 10, 86400)
    if "stable_checks" in payload:
        rule.stable_checks = _validate_number(payload, "stable_checks", "稳定判定次数", 1, 20)
    if "session_window_minutes" in payload:
        rule.session_window_minutes = _validate_number(payload, "session_window_minutes", "变更会话窗口", 1, 1440)
    applied = 0
    if payload.get("apply_to_systems", True):
        applied = apply_language_rule_to_matching_systems(rule)
    db.session.commit()
    systems = MonitoredSystem.query.order_by(MonitoredSystem.id.asc()).all()
    message = "开发语言规则已保存"
    if applied:
        message = f"开发语言规则已保存，并已同步应用到 {applied} 个业务系统"
    return jsonify({"rule": _serialize(rule, systems), "applied_systems": applied, "message": message})


@bp.post("/<int:rule_id>/apply")
def apply_language_rule(rule_id):
    rule = _get_language_rule(rule_id)
    applied = apply_language_rule_to_matching_systems(rule)
    db.session.commit()
    systems = MonitoredSystem.query.order_by(MonitoredSystem.id.asc()).all()
    return jsonify({
        "rule": _serialize(rule, systems),
        "applied_systems": applied,
        "message": f"已应用到 {applied} 个使用 {rule.name} 的业务系统",
    })


@bp.delete("/<int:rule_id>")
def delete_language_rule(rule_id):
    rule = _get_language_rule(rule_id)
    if rule.builtin:
        raise ApiError("系统内置开发语言规则不能删除", 409)
    db.session.delete(rule)
    db.session.commit()
    return jsonify({"message": "开发语言规则删除成功"})