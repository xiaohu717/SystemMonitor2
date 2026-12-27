import io
import shlex
import socket
import time
from pathlib import Path

import paramiko

from ..crypto import decrypt_json
from ..utils import ApiError, utcnow
from .output_encoding import decode_output


def _load_private_key(private_key, passphrase=None):
    key_types = [paramiko.RSAKey, paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.DSSKey]
    last_error = None
    for key_type in key_types:
        try:
            return key_type.from_private_key(io.StringIO(private_key), password=passphrase or None)
        except Exception as exc:
            last_error = exc
    raise ValueError("私钥格式不正确或私钥密码错误") from last_error


def _ssh_execute(server, credentials, command, timeout):
    host = server.ip_address
    port = server.port or 22
    username = server.username
    if not username:
        raise ValueError("SSH 用户名未配置")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    connect_kwargs = {
        "hostname": host,
        "port": port,
        "username": username,
        "timeout": timeout,
        "banner_timeout": timeout,
        "auth_timeout": timeout,
        "allow_agent": False,
        "look_for_keys": False,
    }
    if server.auth_type == "private_key":
        private_key = credentials.get("private_key") or ""
        if not private_key:
            raise ValueError("SSH 私钥未配置")
        connect_kwargs["pkey"] = _load_private_key(private_key, credentials.get("passphrase"))
        connect_kwargs["password"] = credentials.get("passphrase") or None
    else:
        password = credentials.get("password") or ""
        if not password:
            raise ValueError("SSH 密码未配置")
        connect_kwargs["password"] = password
    client.connect(**connect_kwargs)
    try:
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        channel = stdout.channel
        channel.settimeout(timeout)
        exit_code = channel.recv_exit_status()
        output = decode_output(stdout.read())
        error = decode_output(stderr.read())
        return exit_code, output, error
    finally:
        client.close()


def _winrm_session(server, credentials, timeout):
    try:
        import winrm
    except ImportError as exc:
        raise ValueError("Windows WinRM 组件未安装") from exc
    if not server.username or not credentials.get("password"):
        raise ValueError("WinRM 用户名或密码未配置")
    port = server.port or (5986 if server.connection_type == "winrm" and server.auth_type == "winrm_ssl" else 5985)
    scheme = "https" if port == 5986 else "http"
    endpoint = f"{scheme}://{server.ip_address}:{port}/wsman"
    return winrm.Session(endpoint, auth=(server.username, credentials["password"]), transport="ntlm", read_timeout_sec=timeout, operation_timeout_sec=max(1, timeout - 1))


def _windows_path_script(path, is_check):
    escaped = path.replace("'", "''")
    if is_check:
        return f"if (Test-Path -LiteralPath '{escaped}') {{ Write-Output 'exists'; exit 0 }} else {{ Write-Output 'missing'; exit 1 }}"
    return "Write-Output 'systemmonitor-ok'"


def probe_server(server, decrypt_credentials=True, timeout=8):
    if server.connection_type == "local":
        return {
            "success": True,
            "status": "local_online",
            "message": "本机简单模式连接正常（无需 SSH/WinRM）",
            "latency_ms": 0,
        }
    if server.connection_type == "agent":
        from .agent_service import agent_is_online

        installed_systems = [item for item in server.systems if item.agent_installed]
        online = any(agent_is_online(item) for item in installed_systems)
        return {
            "success": online,
            "status": "agent_online" if online else "offline",
            "message": "检测代理心跳正常" if online else "尚无在线检测代理，请在目标服务器安装并启动 Agent",
            "latency_ms": 0,
        }
    if not server.credential_ciphertext:
        return {"success": False, "status": "offline", "message": "服务器连接凭证未配置", "latency_ms": 0}
    try:
        credentials = decrypt_json(server.credential_ciphertext) if decrypt_credentials else {}
    except ValueError as exc:
        return {"success": False, "status": "offline", "message": str(exc), "latency_ms": 0}

    started = time.perf_counter()
    try:
        if server.connection_type == "ssh":
            command = "cmd /c echo systemmonitor-ok" if server.os_type == "windows" else "printf systemmonitor-ok"
            exit_code, output, error = _ssh_execute(server, credentials, command, timeout)
            if exit_code != 0:
                raise ValueError(error or f"远程命令返回状态码 {exit_code}")
            if "systemmonitor-ok" not in output:
                raise ValueError("远程主机未返回预期响应")
        elif server.connection_type == "winrm":
            session = _winrm_session(server, credentials, timeout)
            result = session.run_ps("Write-Output 'systemmonitor-ok'")
            if result.status_code != 0:
                raise ValueError(decode_output(result.std_err) or f"WinRM 返回状态码 {result.status_code}")
            if "systemmonitor-ok" not in decode_output(result.std_out):
                raise ValueError("远程主机未返回预期响应")
        elif server.connection_type == "rdp":
            port = server.port or 3389
            with socket.create_connection((server.ip_address, port), timeout=max(1, timeout)):
                pass
            latency = int((time.perf_counter() - started) * 1000)
            return {
                "success": True,
                "status": "online",
                "message": "RDP 端口连接正常；登录凭证已加密保存（RDP 模式无法由服务端自动执行远程命令）",
                "latency_ms": latency,
            }
        else:
            raise ValueError("不支持的连接方式")
        latency = int((time.perf_counter() - started) * 1000)
        return {"success": True, "status": "online", "message": "服务器连接成功", "latency_ms": latency}
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return {"success": False, "status": "offline", "message": f"连接失败：{exc}", "latency_ms": latency}


def test_server_connection(server, timeout=None):
    from flask import current_app

    result = probe_server(server, timeout=timeout or current_app.config["CONNECTION_TIMEOUT_SECONDS"])
    server.status = result["status"]
    server.last_checked_at = utcnow()
    server.last_error = None if result["success"] else result["message"]
    return result


def validate_path_on_server(server, deployment_path, timeout=None):
    """Validate a deployment path against the selected server without changing database state."""
    from flask import current_app

    if not server:
        raise ApiError("所属服务器不存在", 404)
    path = str(deployment_path or "").strip()
    if not path:
        raise ApiError("部署路径不能为空")
    if len(path) > 1000:
        raise ApiError("部署路径长度不能超过 1000 个字符")
    if server.connection_type == "local":
        target = Path(path).expanduser()
        exists = target.exists() and target.is_dir()
        message = "部署路径存在且本机可访问" if exists else f"部署路径不存在或本机不可访问：{path}"
        if not exists:
            raise ApiError(message, 404)
        return {
            "exists": True,
            "path": path,
            "message": message,
            "checked_at": utcnow(),
        }
    if server.connection_type == "agent":
        raise ApiError("Agent 连接模式无法在服务端直接验证路径，请启动检测代理完成首次扫描", 400)
    if server.connection_type == "rdp":
        raise ApiError("RDP 模式无法在服务端直接验证远程路径，请通过 RDP 登录目标服务器安装检测代理并由首次扫描自动验证", 400)
    if not server.credential_ciphertext:
        raise ApiError("服务器连接凭证未配置，无法验证部署路径", 400)
    try:
        credentials = decrypt_json(server.credential_ciphertext)
    except ValueError as exc:
        raise ApiError(str(exc), 400) from exc
    timeout = timeout or current_app.config["CONNECTION_TIMEOUT_SECONDS"]
    try:
        if server.connection_type == "ssh":
            if server.os_type == "windows":
                script = _windows_path_script(path, True)
                command = f'powershell -NoProfile -NonInteractive -Command "{script}"'
            else:
                command = f"test -e -- {shlex.quote(path)} && printf exists || printf missing"
            exit_code, output, error = _ssh_execute(server, credentials, command, timeout)
            exists = "exists" in output
            if not exists and "missing" not in output and exit_code != 0:
                raise ValueError(error or f"远程命令返回状态码 {exit_code}")
        elif server.connection_type == "winrm":
            session = _winrm_session(server, credentials, timeout)
            result = session.run_ps(_windows_path_script(path, True))
            exists = result.status_code == 0 and "exists" in decode_output(result.std_out)
        else:
            raise ValueError("不支持的连接方式")
        message = "部署路径存在且可访问" if exists else f"部署路径不存在或不可访问：{path}"
        if not exists:
            raise ApiError(message, 404)
        return {
            "exists": True,
            "path": path,
            "message": message,
            "checked_at": utcnow(),
        }
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(f"路径验证失败：{exc}", 502) from exc


def validate_system_path(system, timeout=None):
    server = system.server
    try:
        result = validate_path_on_server(server, system.deployment_path, timeout=timeout)
    except ApiError as exc:
        if exc.status_code in (404, 502):
            system.path_valid = False
            system.path_checked_at = utcnow()
            system.path_validation_message = exc.message
        raise
    system.path_valid = True
    system.path_checked_at = result["checked_at"]
    system.path_validation_message = result["message"]
    return result


def execute_remote_command(server, command, timeout=120):
    """Execute a command/script on the target server using its configured SSH/WinRM credentials."""
    if server.connection_type == "rdp":
        raise ValueError("RDP 模式用于远程桌面登录，不能由服务端直接执行远程命令")
    if server.connection_type not in ("ssh", "winrm"):
        raise ValueError("当前服务器不是 SSH 或 WinRM 连接方式")
    if not server.credential_ciphertext:
        raise ValueError("服务器连接凭证未配置")
    credentials = decrypt_json(server.credential_ciphertext)
    if server.connection_type == "ssh":
        return _ssh_execute(server, credentials, command, timeout)
    session = _winrm_session(server, credentials, timeout)
    result = session.run_ps(command)
    return (
        result.status_code,
        decode_output(result.std_out),
        decode_output(result.std_err),
    )
