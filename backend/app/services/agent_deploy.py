import base64
import os
import subprocess
import time
import traceback
from pathlib import Path

from ..extensions import db
from ..models import Alert, ApprovedChange, ChangeEvent, ChangeSession, MonitoredSystem, Notification, Scan, ScanFile
from .agent_service import get_server_agent_token, get_system_agent_token
from .audit import record_audit_event
from .connection import execute_remote_command
from .output_encoding import decode_output


def _escape_ps(value: str) -> str:
    return str(value).replace("'", "''")


def _windows_install_script(base_url: str, token: str) -> str:
    return f"""$ErrorActionPreference = 'Stop'
$serverUrl = '{_escape_ps(base_url)}'
$token = '{_escape_ps(token)}'
$installer = Join-Path $env:TEMP 'systemmonitor-install-agent.ps1'
Invoke-WebRequest -Uri ($serverUrl + '/api/agent/install.ps1') -OutFile $installer -UseBasicParsing
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $installer -ServerUrl "$serverUrl" -Token "$token" -SystemMode
"""


def _linux_install_script(base_url: str, token: str) -> str:
    safe_url = _escape_ps(base_url)
    safe_token = _escape_ps(token)
    return f"""set -e
SERVER_URL='{safe_url}'
TOKEN='{safe_token}'
curl -fsSL "$SERVER_URL/api/agent/install.sh" | bash -s -- --server-url "$SERVER_URL" --token "$TOKEN"
"""


def build_remote_install_command(server, base_url: str, token: str):
    if server.os_type == "windows":
        script = _windows_install_script(base_url, token)
        if server.connection_type == "winrm":
            return script
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        return f"powershell.exe -NoProfile -ExecutionPolicy Bypass -EncodedCommand {encoded}"
    script = _linux_install_script(base_url, token)
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return f"echo {encoded} | base64 -d | bash"


def _local_install_command(server, base_url: str, token: str):
    agent_dir = Path(__file__).resolve().parents[3] / "agent"
    if server.os_type == "windows":
        script = agent_dir / "install_windows.ps1"
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-ServerUrl",
            base_url.rstrip("/"),
            "-Token",
            token,
            "-LocalMode",
        ]
    script = agent_dir / "install_linux.sh"
    return [
        "bash",
        str(script),
        "--server-url",
        base_url.rstrip("/"),
        "--token",
        token,
    ]


def _render_command(args, token: str):
    rendered = []
    for arg in args:
        value = str(arg).replace(str(token), "smk_***")
        if any(char in value for char in (" ", "\t", '"')):
            value = '"' + value.replace('"', '\\"') + '"'
        rendered.append(value)
    return " ".join(rendered)


def describe_install_command(server, base_url: str, token: str):
    base_url = base_url.rstrip("/")
    if server.connection_type == "local":
        return {
            "transport": "local",
            "command": _render_command(_local_install_command(server, base_url, token), token),
        }
    masked_token = "smk_***"
    if server.os_type == "windows":
        return {
            "transport": "winrm" if server.connection_type == "winrm" else "ssh",
            "command": _windows_install_script(base_url, masked_token),
        }
    return {
        "transport": "ssh",
        "command": _linux_install_script(base_url, masked_token),
    }


def _execute_local_install(server, base_url: str, token: str, timeout: int = 120):
    if server.os_type == "windows":
        if os.name != "nt":
            raise ValueError("本机简单模式的 Windows 服务器只能在 Windows 后端主机上使用")
        if not (Path(__file__).resolve().parents[3] / "agent" / "install_windows.ps1").exists():
            raise ValueError("Windows 本机安装脚本不存在")
    else:
        if os.name == "nt":
            raise ValueError("本机简单模式的 Linux 服务器只能在 Linux 后端主机上使用")
        if not (Path(__file__).resolve().parents[3] / "agent" / "install_linux.sh").exists():
            raise ValueError("Linux 本机安装脚本不存在")
    command = _local_install_command(server, base_url, token)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"本机安装超时（{timeout} 秒）") from exc
    return result.returncode, decode_output(result.stdout), decode_output(result.stderr)


def deploy_server_agent(server, base_url: str, token: str, timeout: int = 120):
    if server.connection_type not in ("ssh", "winrm", "local"):
        if server.connection_type == "rdp":
            raise ValueError("RDP 模式无法由服务端自动安装检测程序；请通过 RDP 登录目标服务器后执行安装命令")
        raise ValueError("当前服务器不是 SSH/WinRM/本机简单模式，无法自动安装；请在目标服务器手动执行安装命令")
    if not token:
        raise ValueError("服务器检测代理令牌不可用，请先轮换令牌")

    command_description = describe_install_command(server, base_url, token)
    record_audit_event(
        "info",
        "install",
        "install.command",
        f"执行安装命令（{command_description['transport']}）：{command_description['command']}",
        request_payload={
            "server_id": server.id,
            "server_name": server.name,
            "server_ip": server.ip_address,
            "connection_type": server.connection_type,
            "os_type": server.os_type,
            "server_url": base_url.rstrip("/"),
            "transport": command_description["transport"],
            "command": command_description["command"],
        },
        entity_id=server.id,
    )

    started = time.perf_counter()
    try:
        if server.connection_type == "local":
            exit_code, output, error = _execute_local_install(server, base_url, token, timeout=timeout)
        else:
            if not server.credential_ciphertext:
                raise ValueError("服务器 SSH/WinRM 连接凭证未配置")
            command = build_remote_install_command(server, base_url.rstrip("/"), token)
            exit_code, output, error = execute_remote_command(server, command, timeout=timeout)
    except Exception as exc:
        record_audit_event(
            "error",
            "install",
            "install.command_result",
            f"安装命令执行异常：{exc}",
            response_payload={"error": str(exc), "transport": command_description["transport"]},
            status_code=500,
            entity_id=server.id,
            error_message=str(exc),
            traceback_text="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
        raise

    duration_ms = int((time.perf_counter() - started) * 1000)
    command_result = {
        "exit_code": exit_code,
        "stdout": (output or "")[:8000],
        "stderr": (error or "")[:8000],
        "duration_ms": duration_ms,
    }
    record_audit_event(
        "info" if exit_code == 0 else "error",
        "install",
        "install.command_result",
        f"安装命令执行完成，退出码 {exit_code}",
        response_payload=command_result,
        status_code=200 if exit_code == 0 else 500,
        entity_id=server.id,
        error_message=(error or output)[:4000] if exit_code != 0 else None,
        duration_ms=duration_ms,
    )

    if exit_code != 0:
        detail = (error or output or f"安装命令返回状态码 {exit_code}")[:1500]
        raise RuntimeError(detail)
    return {
        "exit_code": exit_code,
        "server_url": base_url.rstrip("/"),
        "transport": command_description["transport"],
        "command": command_description["command"],
        "output": (output or "检测程序安装完成")[:2000],
        "error": error[:1000] if error else "",
    }


def deploy_agent_to_server(system, base_url: str, timeout: int = 120):
    """Compatibility wrapper for callers that still pass a system object."""
    server = system.server
    token = get_system_agent_token(system)
    if server.agent:
        token = get_server_agent_token(server.agent) or token
    return deploy_server_agent(server, base_url, token, timeout=timeout)


def reset_server_detection_data(server):
    aggregated = {
        "notifications": 0,
        "alerts": 0,
        "change_events": 0,
        "change_sessions": 0,
        "scan_files": 0,
        "scans": 0,
        "approvals": 0,
    }
    systems = MonitoredSystem.query.filter_by(server_id=server.id).order_by(MonitoredSystem.id.asc()).all()
    for system in systems:
        counts = reset_system_detection_data(system)
        for key, value in counts.items():
            aggregated[key] = aggregated.get(key, 0) + value
    if server.agent:
        server.agent.installed = False
        server.agent.version = None
        server.agent.last_seen_at = None
        server.agent.hostname = None
    db.session.flush()
    return aggregated

def reset_system_detection_data(system):
    """Clear historical monitoring data for one system and prepare a clean reinstall."""
    counts = {}
    system_id = system.id

    counts["notifications"] = Notification.query.filter_by(system_id=system_id).delete(synchronize_session=False)
    counts["alerts"] = Alert.query.filter_by(system_id=system_id).delete(synchronize_session=False)
    counts["change_events"] = ChangeEvent.query.filter_by(system_id=system_id).delete(synchronize_session=False)
    counts["change_sessions"] = ChangeSession.query.filter_by(system_id=system_id).delete(synchronize_session=False)

    scan_id_subquery = db.session.query(Scan.id).filter(Scan.system_id == system_id)
    counts["scan_files"] = ScanFile.query.filter(ScanFile.scan_id.in_(scan_id_subquery)).delete(synchronize_session=False)
    counts["scans"] = Scan.query.filter_by(system_id=system_id).delete(synchronize_session=False)

    counts["approvals"] = ApprovedChange.query.filter_by(system_id=system_id).delete(synchronize_session=False)

    system.agent_installed = False
    system.agent_version = None
    system.agent_last_seen_at = None
    system.agent_hostname = None
    system.latest_fingerprint = None
    system.last_scan_at = None
    system.last_success_at = None
    if system.rule:
        system.rule.last_run_at = None
    db.session.flush()
    return counts
