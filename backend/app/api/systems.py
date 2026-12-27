from flask import Blueprint, Response, jsonify, request
from sqlalchemy import or_

from ..constants import CONNECTION_TYPES, DEFAULT_EXCLUDE_PATTERNS, DEFAULT_INCLUDE_PATTERNS, ENVIRONMENTS
from ..extensions import db
from ..models import MonitorRule, MonitoredSystem, Server
from ..serializers import rule_to_dict, system_to_dict
from ..services.agent_urls import resolve_agent_base_url
from ..services.agent_deploy import reset_system_detection_data
from ..services.agent_package import build_server_agent_package
from ..services.agent_service import (
    build_agent_setup,
    build_server_agent_setup,
    set_server_agent_token,
    set_system_agent_token,
)
from ..services.server_agent_deploy import ServerAgentDeployError, reinstall_server_agent
from ..services.connection import validate_path_on_server, validate_system_path
from ..services.language_rules import apply_language_rule, find_language_rule
from ..utils import ApiError, paginate, utcnow

bp = Blueprint("systems", __name__)


def _get_system(system_id):
    system = db.session.get(MonitoredSystem, system_id)
    if not system:
        raise ApiError("业务系统不存在", 404)
    return system


def _apply_system(system, payload, creating=False):
    previous_server_id = system.server_id
    previous_deployment_path = system.deployment_path
    if "name" in payload or creating:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ApiError("系统名称不能为空")
        duplicate = MonitoredSystem.query.filter(
            MonitoredSystem.name == name, MonitoredSystem.id != (system.id or 0)
        ).first()
        if duplicate:
            raise ApiError("业务系统名称已存在", 409)
        system.name = name
    if "owner" in payload or creating:
        owner = str(payload.get("owner") or "").strip()
        if not owner:
            raise ApiError("系统负责人不能为空")
        system.owner = owner
    if "environment" in payload or creating:
        environment = str(payload.get("environment") or "production").strip()
        if environment not in ENVIRONMENTS:
            raise ApiError("所属环境不正确")
        system.environment = environment
    if "language" in payload or creating:
        language = str(payload.get("language") or "").strip()
        if not language:
            raise ApiError("开发语言不能为空")
        system.language = language
    if "server_id" in payload or creating:
        try:
            server_id = int(payload.get("server_id"))
        except (TypeError, ValueError) as exc:
            raise ApiError("请选择所属服务器") from exc
        server = db.session.get(Server, server_id)
        if not server:
            raise ApiError("所属服务器不存在", 404)
        system.server = server
    if "deployment_path" in payload or creating:
        path = str(payload.get("deployment_path") or "").strip()
        if not path:
            raise ApiError("部署路径不能为空")
        if len(path) > 1000:
            raise ApiError("部署路径长度不能超过 1000 个字符")
        system.deployment_path = path
    current_server_id = system.server.id if system.server is not None else system.server_id
    if not creating and (current_server_id != previous_server_id or system.deployment_path != previous_deployment_path):
        system.path_valid = None
        system.path_checked_at = None
        system.path_validation_message = "部署路径已修改，需重新验证"
    validation = payload.get("path_validation")
    if isinstance(validation, dict) and validation.get("valid") is True:
        try:
            validated_server_id = int(validation.get("server_id"))
        except (TypeError, ValueError):
            validated_server_id = None
        validated_path = str(validation.get("path") or "").strip()
        if validated_server_id == current_server_id and validated_path == system.deployment_path:
            system.path_valid = True
            system.path_checked_at = utcnow()
            system.path_validation_message = "部署路径存在且可访问"
    if "description" in payload:
        system.description = str(payload.get("description") or "").strip() or None


@bp.get("")
def list_systems():
    query = MonitoredSystem.query
    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                MonitoredSystem.name.ilike(pattern),
                MonitoredSystem.owner.ilike(pattern),
                MonitoredSystem.deployment_path.ilike(pattern),
            )
        )
    server_id = request.args.get("server_id", type=int)
    if server_id:
        query = query.filter(MonitoredSystem.server_id == server_id)
    environment = (request.args.get("environment") or "").strip()
    if environment:
        query = query.filter(MonitoredSystem.environment == environment)
    query = query.order_by(MonitoredSystem.id.asc())
    items, meta = paginate(query, default_per_page=50)
    return jsonify({"items": [system_to_dict(item) for item in items], "meta": meta})


@bp.post("")
def create_system():
    payload = request.get_json(silent=True) or {}
    system = MonitoredSystem()
    _apply_system(system, payload, creating=True)
    set_system_agent_token(system)
    rule = MonitorRule(
        include_patterns=list(DEFAULT_INCLUDE_PATTERNS),
        exclude_patterns=list(DEFAULT_EXCLUDE_PATTERNS),
        interval_seconds=300,
        stable_checks=3,
        session_window_minutes=30,
        enabled=False,
    )
    language_rule = find_language_rule(system.language)
    if language_rule:
        apply_language_rule(rule, language_rule)
    system.rule = rule
    db.session.add(system)
    db.session.commit()
    setup = build_agent_setup(system, resolve_agent_base_url(system.server))
    return jsonify({"system": system_to_dict(system), "agent_setup": setup, "message": "业务系统创建成功"}), 201


@bp.get("/<int:system_id>")
def get_system(system_id):
    system = _get_system(system_id)
    return jsonify({"system": system_to_dict(system, detail=True)})


@bp.put("/<int:system_id>")
def update_system(system_id):
    system = _get_system(system_id)
    payload = request.get_json(silent=True) or {}
    previous_language = system.language
    _apply_system(system, payload, creating=False)
    if system.language != previous_language:
        language_rule = find_language_rule(system.language)
        if language_rule and system.rule:
            apply_language_rule(system.rule, language_rule)
    db.session.commit()
    return jsonify({"system": system_to_dict(system), "message": "业务系统更新成功"})


@bp.delete("/<int:system_id>")
def delete_system(system_id):
    system = _get_system(system_id)
    # Greenplum/大数据量场景下不能依赖 ORM 逐条级联删除历史快照，
    # 先按依赖顺序批量清理，再删除系统和监控规则。
    reset_system_detection_data(system)
    db.session.delete(system)
    db.session.commit()
    return jsonify({"message": "业务系统删除成功"})


@bp.post("/validate-path")
def validate_input_path():
    """Validate a path entered in the system form before the system is saved."""
    payload = request.get_json(silent=True) or {}
    path = str(payload.get("deployment_path") or "").strip()
    if not path:
        raise ApiError("部署路径不能为空")
    if len(path) > 1000:
        raise ApiError("部署路径长度不能超过 1000 个字符")
    try:
        server_id = int(payload.get("server_id"))
    except (TypeError, ValueError) as exc:
        raise ApiError("请选择所属服务器") from exc
    server = db.session.get(Server, server_id)
    if not server:
        raise ApiError("所属服务器不存在", 404)
    result = validate_path_on_server(server, path)
    return jsonify({
        "result": result,
        "path": path,
        "server_id": server.id,
        "path_valid": True,
        "message": result["message"],
    })


@bp.post("/<int:system_id>/validate-path")
def validate_path(system_id):
    system = _get_system(system_id)
    try:
        result = validate_system_path(system)
    except ApiError:
        db.session.commit()
        raise
    db.session.commit()
    return jsonify({"result": result, "system": system_to_dict(system), "message": result["message"]})


def _can_auto_install(server):
    return bool(
        server
        and (
            server.connection_type == "local"
            or (
                server.connection_type in ("ssh", "winrm")
                and server.credential_ciphertext
            )
        )
    )


@bp.get("/<int:system_id>/agent-setup")
def agent_setup(system_id):
    system = _get_system(system_id)
    server = system.server
    setup = build_server_agent_setup(server, resolve_agent_base_url(server))
    if not setup:
        raise ApiError("检测代理令牌不可用，请重新生成安装令牌", 409)
    db.session.commit()
    agent = system_to_dict(system)["agent"]
    return jsonify({
        "agent_setup": setup,
        "agent": agent,
        "agent_install_required": not agent["installed"],
        "can_remote_install": _can_auto_install(server),
        "server_name": server.name,
        "server_ip": server.ip_address,
        "server_os_type": server.os_type,
        "connection_type": server.connection_type,
        "connection_label": CONNECTION_TYPES.get(server.connection_type, server.connection_type),
        "has_remote_credentials": bool(server.credential_ciphertext),
        "shared_agent": True,
        "systems_count": setup.get("systems_count", 1),
        "enabled_systems_count": setup.get("enabled_systems_count", 0),
    })


@bp.get("/<int:system_id>/agent-package")
def system_agent_package(system_id):
    system = _get_system(system_id)
    server = system.server
    try:
        payload, filename = build_server_agent_package(server, resolve_agent_base_url(server))
    except ValueError as exc:
        raise ApiError(str(exc), 409) from exc
    db.session.commit()
    response = Response(payload, mimetype="application/zip")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/<int:system_id>/rotate-agent-token")
def rotate_agent_token(system_id):
    system = _get_system(system_id)
    server = system.server
    set_server_agent_token(server)
    for item in server.systems:
        item.agent_installed = False
        item.agent_version = None
        item.agent_last_seen_at = None
        item.agent_hostname = None
    db.session.commit()
    setup = build_server_agent_setup(server, resolve_agent_base_url(server))
    db.session.commit()
    return jsonify({
        "agent_setup": setup,
        "system": system_to_dict(system),
        "message": "该服务器检测代理令牌已轮换，请使用新令牌重新部署检测程序",
    })


@bp.post("/<int:system_id>/deploy-agent")
def deploy_agent(system_id):
    system = _get_system(system_id)
    server = system.server
    if not server or server.connection_type not in ("ssh", "winrm", "local"):
        if server and server.connection_type == "rdp":
            raise ApiError("RDP 模式无法由服务端自动安装检测程序；请通过 RDP 登录目标服务器后执行安装命令或运行安装包", 400)
        raise ApiError("当前服务器不是 SSH/WinRM/本机简单模式，无法自动安装；请在目标服务器执行安装命令", 400)
    if server.connection_type != "local" and not server.credential_ciphertext:
        raise ApiError("服务器 SSH/WinRM 连接凭证未配置，无法远程安装", 400)

    try:
        result = reinstall_server_agent(server, resolve_agent_base_url(server), timeout=120)
    except ServerAgentDeployError as exc:
        raise ApiError(
            f"远程安装失败：{exc.message}",
            502,
            details={"reset": exc.reset_counts, "deployment": exc.deployment},
        ) from exc

    db.session.rollback()
    refreshed = db.session.get(MonitoredSystem, system_id)
    serialized = system_to_dict(refreshed)
    return jsonify({
        "message": result["message"],
        "agent_scope": "server",
        "server_id": result["server_id"],
        "deployment": result["deployment"],
        "reset": result["reset"],
        "verification": result["verification"],
        "system": serialized,
        "agent": serialized["agent"],
    })
