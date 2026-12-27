import ipaddress

from flask import Blueprint, Response, jsonify, request
from sqlalchemy import or_

from ..constants import AUTH_TYPES, CONNECTION_TYPES, OS_TYPES
from ..crypto import encrypt_json
from ..extensions import db
from ..models import Server
from ..serializers import server_to_dict
from ..services.agent_service import build_server_agent_setup, set_server_agent_token
from ..services.agent_urls import resolve_agent_base_url
from ..services.agent_package import build_server_agent_package
from ..services.connection import test_server_connection
from ..services.rdp_launcher import (
    build_rdp_file_content,
    launch_rdp_session,
    rdp_address,
    safe_rdp_filename,
)
from ..services.server_agent_deploy import ServerAgentDeployError, reinstall_server_agent
from ..utils import ApiError, paginate

bp = Blueprint("servers", __name__)


def _get_server(server_id):
    server = db.session.get(Server, server_id)
    if not server:
        raise ApiError("服务器不存在", 404)
    return server


def _validate_and_apply(server, payload, creating=False):
    previous_auth = server.auth_type
    previous_connection = server.connection_type
    if "name" in payload or creating:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ApiError("服务器名称不能为空")
        duplicate = Server.query.filter(Server.name == name, Server.id != (server.id or 0)).first()
        if duplicate:
            raise ApiError("服务器名称已存在", 409)
        server.name = name
    if "ip_address" in payload or creating:
        ip = str(payload.get("ip_address") or "").strip()
        try:
            ipaddress.ip_address(ip)
        except ValueError as exc:
            raise ApiError("IP 地址格式不正确") from exc
        server.ip_address = ip
    if "os_type" in payload or creating:
        os_type = str(payload.get("os_type") or "").strip()
        if os_type not in OS_TYPES:
            raise ApiError("操作系统类型仅支持 Windows 或 Linux")
        server.os_type = os_type
    if "connection_type" in payload or creating:
        connection_type = str(payload.get("connection_type") or "ssh").strip()
        if connection_type not in CONNECTION_TYPES:
            raise ApiError("不支持的服务器连接方式")
        if connection_type == "rdp" and server.os_type != "windows":
            raise ApiError("RDP 模式仅支持 Windows 服务器")
        server.connection_type = connection_type
    if "description" in payload:
        server.description = str(payload.get("description") or "").strip() or None

    if server.connection_type in ("agent", "local"):
        server.port = None
        server.username = None
        server.auth_type = "none"
        server.credential_ciphertext = None
        server.credential_hint = "本机模式无需远程凭证" if server.connection_type == "local" else "由检测代理令牌认证"
        server.status = "unchecked" if creating else server.status
        return

    if "port" in payload or creating:
        raw_port = payload.get("port")
        if raw_port in (None, ""):
            if server.connection_type == "ssh":
                server.port = 22
            elif server.connection_type == "winrm":
                server.port = 5985
            elif server.connection_type == "rdp":
                server.port = 3389
            else:
                server.port = None
        else:
            try:
                port = int(raw_port)
            except (TypeError, ValueError) as exc:
                raise ApiError("端口必须为整数") from exc
            if port < 1 or port > 65535:
                raise ApiError("端口范围为 1-65535")
            server.port = port
    if "username" in payload or creating:
        username = str(payload.get("username") or "").strip()
        if not username:
            raise ApiError("远程连接用户名不能为空")
        server.username = username

    auth_type = str(payload.get("auth_type") or server.auth_type or "password").strip()
    if server.connection_type in ("winrm", "rdp"):
        auth_type = "password"
    if "auth_type" in payload or creating:
        if auth_type not in AUTH_TYPES or auth_type == "none":
            raise ApiError("认证方式不正确")
        server.auth_type = auth_type

    credential = payload.get("credential") if isinstance(payload.get("credential"), dict) else {}
    password = payload.get("password") if "password" in payload else credential.get("password")
    private_key = payload.get("private_key") if "private_key" in payload else credential.get("private_key")
    passphrase = payload.get("passphrase") if "passphrase" in payload else credential.get("passphrase")

    identity_changed = (not creating) and (
        server.connection_type != previous_connection or server.auth_type != previous_auth
    )
    credential_supplied = bool(private_key if server.auth_type == "private_key" else password)
    if identity_changed and not credential_supplied:
        server.credential_ciphertext = None
        server.credential_hint = None

    if server.auth_type == "private_key":
        if private_key:
            secret = {
                "private_key": str(private_key),
                "passphrase": str(passphrase or ""),
            }
            server.credential_ciphertext = encrypt_json(secret)
            server.credential_hint = "私钥已加密保存"
        elif creating and not server.credential_ciphertext:
            raise ApiError("请填写 SSH 私钥")
        elif "private_key" in payload and private_key == "" and server.auth_type != (payload.get("_previous_auth_type") or server.auth_type):
            raise ApiError("请填写 SSH 私钥")
    else:
        if password:
            server.credential_ciphertext = encrypt_json({"password": str(password)})
            server.credential_hint = "RDP 密码已加密保存" if server.connection_type == "rdp" else "密码已加密保存"
        elif creating and not server.credential_ciphertext:
            raise ApiError("请填写远程连接密码")
        elif "password" in payload and password == "":
            # An empty value on update means "keep the existing secret".
            pass

    if not server.credential_ciphertext:
        if creating:
            raise ApiError("请配置服务器连接凭证")
        if identity_changed:
            raise ApiError("连接方式或认证方式已变更，请重新填写连接凭证")


@bp.get("")
def list_servers():
    query = Server.query
    search = (request.args.get("search") or "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Server.name.ilike(pattern), Server.ip_address.ilike(pattern)))
    os_type = (request.args.get("os_type") or "").strip()
    if os_type:
        query = query.filter(Server.os_type == os_type)
    status = (request.args.get("status") or "").strip()
    if status:
        query = query.filter(Server.status == status)
    query = query.order_by(Server.created_at.desc(), Server.id.desc())
    items, meta = paginate(query, default_per_page=20)
    return jsonify({"items": [server_to_dict(item) for item in items], "meta": meta})


@bp.post("")
def create_server():
    payload = request.get_json(silent=True) or {}
    server = Server()
    _validate_and_apply(server, payload, creating=True)
    db.session.add(server)
    db.session.commit()
    return jsonify({"server": server_to_dict(server), "message": "服务器创建成功"}), 201


@bp.get("/<int:server_id>")
def get_server(server_id):
    server = _get_server(server_id)
    data = server_to_dict(server)
    data["systems"] = [
        {"id": item.id, "name": item.name, "deployment_path": item.deployment_path, "environment": item.environment}
        for item in server.systems
    ]
    return jsonify({"server": data})


@bp.put("/<int:server_id>")
def update_server(server_id):
    server = _get_server(server_id)
    payload = request.get_json(silent=True) or {}
    _validate_and_apply(server, payload, creating=False)
    db.session.commit()
    return jsonify({"server": server_to_dict(server), "message": "服务器更新成功"})


@bp.delete("/<int:server_id>")
def delete_server(server_id):
    server = _get_server(server_id)
    if server.systems:
        raise ApiError(f"该服务器下仍关联 {len(server.systems)} 个业务系统，请先解除关联", 409)
    db.session.delete(server)
    db.session.commit()
    return jsonify({"message": "服务器删除成功"})


def _require_rdp_server(server):
    if server.connection_type != "rdp":
        raise ApiError("当前服务器不是 RDP 连接模式", 400)
    if server.os_type != "windows":
        raise ApiError("RDP 模式仅支持 Windows 服务器", 400)


@bp.get("/<int:server_id>/rdp-file")
def download_rdp_file(server_id):
    server = _get_server(server_id)
    _require_rdp_server(server)
    payload = build_rdp_file_content(server).encode("utf-16")
    filename = safe_rdp_filename(server)
    response = Response(payload, mimetype="application/x-rdp")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/<int:server_id>/open-rdp")
def open_rdp_connection(server_id):
    server = _get_server(server_id)
    _require_rdp_server(server)
    try:
        launched = launch_rdp_session(server)
    except OSError as exc:
        raise ApiError(f"无法打开 Windows 远程桌面：{exc}", 500) from exc
    except RuntimeError as exc:
        raise ApiError(str(exc), 400) from exc
    auto_login = bool(launched.get("auto_login"))
    return jsonify({
        "launched": True,
        "auto_login": auto_login,
        "message": "已打开 Windows 远程桌面并自动使用已保存凭证登录目标服务器" if auto_login else "已打开 Windows 远程桌面窗口；未找到已保存密码，请手动输入",
        "server_id": server.id,
        "server_name": server.name,
        "address": rdp_address(server),
        "username": server.username,
        "process_id": launched.get("pid"),
    })


@bp.post("/<int:server_id>/test")
def test_server(server_id):
    server = _get_server(server_id)
    result = test_server_connection(server)
    db.session.commit()
    return jsonify({
        "result": result,
        "server": server_to_dict(server),
        "message": result["message"],
    })

def _can_auto_install(server):
    return bool(
        server.connection_type == "local"
        or (
            server.connection_type in ("ssh", "winrm")
            and server.credential_ciphertext
        )
    )


@bp.get("/<int:server_id>/agent-setup")
def server_agent_setup(server_id):
    server = _get_server(server_id)
    setup = build_server_agent_setup(server, resolve_agent_base_url(server))
    if not setup:
        raise ApiError("检测代理令牌不可用，请重新生成安装令牌", 409)
    db.session.commit()
    serialized = server_to_dict(server)
    return jsonify({
        "agent_setup": setup,
        "agent": serialized["agent"],
        "agent_install_required": not serialized["agent"]["installed"],
        "can_remote_install": _can_auto_install(server),
        "server_name": server.name,
        "server_ip": server.ip_address,
        "server_os_type": server.os_type,
        "connection_type": server.connection_type,
        "connection_label": CONNECTION_TYPES.get(server.connection_type, server.connection_type),
        "has_remote_credentials": bool(server.credential_ciphertext),
        "shared_agent": True,
        "systems_count": setup.get("systems_count", 0),
        "enabled_systems_count": setup.get("enabled_systems_count", 0),
    })


@bp.get("/<int:server_id>/agent-package")
def server_agent_package(server_id):
    server = _get_server(server_id)
    try:
        payload, filename = build_server_agent_package(server, resolve_agent_base_url(server))
    except ValueError as exc:
        raise ApiError(str(exc), 409) from exc
    db.session.commit()
    response = Response(payload, mimetype="application/zip")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/<int:server_id>/rotate-agent-token")
def rotate_server_agent_token(server_id):
    server = _get_server(server_id)
    set_server_agent_token(server)
    for system in server.systems:
        system.agent_installed = False
        system.agent_version = None
        system.agent_last_seen_at = None
        system.agent_hostname = None
    db.session.commit()
    setup = build_server_agent_setup(server, resolve_agent_base_url(server))
    db.session.commit()
    return jsonify({
        "agent_setup": setup,
        "server": server_to_dict(server),
        "message": "该服务器检测代理令牌已轮换，请使用新令牌重新部署检测程序",
    })


@bp.post("/<int:server_id>/deploy-agent")
def deploy_server_agent(server_id):
    server = _get_server(server_id)
    if server.connection_type not in ("ssh", "winrm", "local"):
        if server.connection_type == "rdp":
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
    refreshed = db.session.get(Server, server_id)
    serialized = server_to_dict(refreshed)
    return jsonify({
        "message": result["message"],
        "agent_scope": "server",
        "server_id": result["server_id"],
        "deployment": result["deployment"],
        "reset": result["reset"],
        "verification": result["verification"],
        "server": serialized,
        "agent": serialized["agent"],
    })
