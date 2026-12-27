import uuid

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import or_

from ..extensions import db
from ..models import MonitorRule, MonitoredSystem
from ..serializers import rule_to_dict
from ..services.agent_service import parse_version
from ..utils import ApiError, paginate, utcnow

bp = Blueprint("rules", __name__)


def _get_rule(rule_id):
    rule = db.session.get(MonitorRule, rule_id)
    if not rule:
        raise ApiError("监控规则不存在", 404)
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


@bp.get("")
def list_rules():
    query = MonitorRule.query.join(MonitoredSystem)
    system_id = request.args.get("system_id", type=int)
    if system_id:
        query = query.filter(MonitorRule.system_id == system_id)
    enabled = request.args.get("enabled")
    if enabled in ("true", "false"):
        query = query.filter(MonitorRule.enabled == (enabled == "true"))
    search = (request.args.get("search") or "").strip()
    if search:
        query = query.filter(
            or_(
                MonitoredSystem.name.ilike(f"%{search}%"),
                MonitoredSystem.owner.ilike(f"%{search}%"),
            )
        )
    query = query.order_by(MonitoredSystem.id.asc())
    items, meta = paginate(query, default_per_page=50)
    return jsonify({"items": [rule_to_dict(item) for item in items], "meta": meta})


@bp.get("/<int:rule_id>")
def get_rule(rule_id):
    return jsonify({"rule": rule_to_dict(_get_rule(rule_id))})


@bp.put("/<int:rule_id>")
def update_rule(rule_id):
    rule = _get_rule(rule_id)
    payload = request.get_json(silent=True) or {}
    previous_include = sorted(str(item) for item in (rule.include_patterns or []))
    previous_exclude = sorted(str(item) for item in (rule.exclude_patterns or []))
    if "include_patterns" in payload:
        patterns = _clean_patterns(payload.get("include_patterns"), "包含文件类型")
        if not patterns:
            raise ApiError("至少配置一个需要监控的文件类型")
        rule.include_patterns = patterns
    if "exclude_patterns" in payload:
        rule.exclude_patterns = _clean_patterns(payload.get("exclude_patterns"), "排除目录")
    if "interval_seconds" in payload:
        try:
            interval = int(payload.get("interval_seconds"))
        except (TypeError, ValueError) as exc:
            raise ApiError("检测间隔必须为整数秒") from exc
        if interval < 10 or interval > 86400:
            raise ApiError("检测间隔范围为 10-86400 秒")
        rule.interval_seconds = interval
    if "stable_checks" in payload:
        try:
            stable_checks = int(payload.get("stable_checks"))
        except (TypeError, ValueError) as exc:
            raise ApiError("稳定判定次数必须为整数") from exc
        if stable_checks < 1 or stable_checks > 20:
            raise ApiError("稳定判定次数范围为 1-20 次")
        rule.stable_checks = stable_checks
    if "session_window_minutes" in payload:
        try:
            window = int(payload.get("session_window_minutes"))
        except (TypeError, ValueError) as exc:
            raise ApiError("变更会话窗口必须为整数分钟") from exc
        if window < 1 or window > 1440:
            raise ApiError("变更会话窗口范围为 1-1440 分钟")
        rule.session_window_minutes = window
    if "enabled" in payload:
        if not isinstance(payload.get("enabled"), bool):
            raise ApiError("enabled 必须为布尔值")
        rule.enabled = payload["enabled"]
    if previous_include != sorted(str(item) for item in (rule.include_patterns or [])) or previous_exclude != sorted(str(item) for item in (rule.exclude_patterns or [])):
        rule.scope_version = uuid.uuid4().hex
        rule.scope_changed_at = utcnow()
    db.session.commit()
    system = rule.system
    agent_install_required = bool(rule.enabled and not system.agent_installed)
    update_required = bool(
        rule.enabled
        and system.agent_installed
        and system.agent_version
        and parse_version(system.agent_version) < parse_version(current_app.config["AGENT_LATEST_VERSION"])
    )
    return jsonify({
        "rule": rule_to_dict(rule),
        "agent_install_required": agent_install_required,
        "agent_update_required": update_required,
        "message": "监控规则已保存" if not rule.enabled else (
            "监控已启用，请在目标服务器安装检测代理" if agent_install_required else "监控规则已保存并启用"
        ),
    })