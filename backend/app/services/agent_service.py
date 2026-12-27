import hashlib
import os
import secrets
from pathlib import Path
from datetime import timedelta

from flask import current_app

from ..crypto import decrypt_text, encrypt_text
from ..extensions import db
from ..models import MonitoredSystem, Server, ServerAgent
from ..utils import ensure_utc, utcnow


def generate_agent_token():
    return "smk_" + secrets.token_urlsafe(32)


def hash_agent_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def set_system_agent_token(system, token=None):
    raw = token or generate_agent_token()
    system.agent_token_hash = hash_agent_token(raw)
    system.agent_token_ciphertext = encrypt_text(raw)
    return raw


def get_system_agent_token(system):
    if not system.agent_token_ciphertext:
        return None
    return decrypt_text(system.agent_token_ciphertext)


def parse_version(value):
    parts = []
    for item in str(value or "0.0.0").strip().split("."):
        digits = "".join(ch for ch in item if ch.isdigit())
        parts.append(int(digits or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def agent_update_available(version):
    if not version:
        return False
    return parse_version(version) < parse_version(current_app.config["AGENT_LATEST_VERSION"])


def _platform_agent_source_path():
    return str((Path(current_app.root_path).parents[1] / "agent" / "systemmonitor_agent.py").resolve())


def _join_server_path(server, base, filename):
    if not base:
        return None
    base_text = str(base).rstrip("\\/")
    if server and server.os_type == "windows":
        return f"{base_text}\\{filename}"
    return f"{base_text}/{filename}"


def default_agent_install_dir(server):
    if not server:
        return None
    if server.os_type == "windows":
        if server.connection_type == "local":
            local_appdata = os.environ.get("LOCALAPPDATA")
            if local_appdata:
                return str(Path(local_appdata) / "SystemMonitor")
            return r"%LOCALAPPDATA%\SystemMonitor"
        return r"C:\ProgramData\SystemMonitor"
    if server.connection_type == "local":
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return "/opt/systemmonitor-agent"
        return str(Path.home() / ".local" / "share" / "systemmonitor-agent")
    return "/opt/systemmonitor-agent"


def _agent_location_info(server, agent=None):
    reported_dir = getattr(agent, "install_dir", None) if agent is not None else None
    reported_agent = getattr(agent, "agent_path", None) if agent is not None else None
    reported_config = getattr(agent, "config_path", None) if agent is not None else None
    install_dir = reported_dir or default_agent_install_dir(server)
    return {
        "install_dir": install_dir,
        "agent_path": reported_agent or _join_server_path(server, install_dir, "systemmonitor_agent.py"),
        "config_path": reported_config or _join_server_path(server, install_dir, "config.json"),
        "log_path": _join_server_path(server, install_dir, "agent.log"),
        "location_reported": bool(reported_dir),
        "source_path": _platform_agent_source_path(),
    }


def agent_is_online(system):
    if not system.agent_last_seen_at:
        return False
    interval = 30
    if system.rule:
        interval = system.rule.interval_seconds
    timeout = max(90, interval * 2 + 30)
    return (utcnow() - ensure_utc(system.agent_last_seen_at)).total_seconds() <= timeout


def agent_info(system):
    if system.server and system.server.agent and (
        system.server.agent.installed or system.server.agent.last_seen_at
    ):
        return server_agent_info(system.server)
    latest = current_app.config["AGENT_LATEST_VERSION"]
    result = {
        "installed": bool(system.agent_installed),
        "version": system.agent_version,
        "latest_version": latest,
        "update_available": bool(system.agent_version and agent_update_available(system.agent_version)),
        "online": agent_is_online(system),
        "last_seen_at": system.agent_last_seen_at,
        "hostname": system.agent_hostname,
        "scope": "system",
    }
    result.update(_agent_location_info(system.server))
    return result


def mark_agent_heartbeat(system, payload, now=None):
    clock = now or utcnow()
    version = str(payload.get("version") or "").strip()[:40]
    if not version:
        raise ValueError("检测程序版本不能为空")
    system.agent_installed = True
    system.agent_version = version
    system.agent_last_seen_at = clock
    system.agent_hostname = str(payload.get("hostname") or "").strip()[:200] or None
    server = system.server
    if server and server.connection_type == "agent":
        server.status = "agent_online"
        server.last_checked_at = clock
        server.last_error = None
    return system


def build_agent_setup(system, base_url):
    base = (base_url or "").rstrip("/")
    token = get_system_agent_token(system)
    if not token:
        return None
    location = _agent_location_info(system.server)
    return {
        "system_id": system.id,
        "system_name": system.name,
        "server_url": base,
        "config_path": location["config_path"],
        "token": token,
        "download_url": f"{base}/api/agent/source",
        "install_script_url": f"{base}/api/agent/install.sh",
        "windows_install_script_url": f"{base}/api/agent/install.ps1",
        "latest_version": current_app.config["AGENT_LATEST_VERSION"],
        "linux_command": (
            f'curl -fsSL "{base}/api/agent/install.sh" | sudo bash -s -- '
            f'--server-url "{base}" --token "{token}"'
        ),
        "windows_command": (
            f'Invoke-WebRequest -Uri "{base}/api/agent/install.ps1" -OutFile "$env:TEMP\\install-agent.ps1"; '
            f'powershell -ExecutionPolicy Bypass -File "$env:TEMP\\install-agent.ps1" '
            f'-ServerUrl "{base}" -Token "{token}"'
        ),
    }

def ensure_server_agent(server):
    if server.agent:
        return server.agent
    agent = ServerAgent(server=server)
    raw = generate_agent_token()
    agent.token_hash = hash_agent_token(raw)
    agent.token_ciphertext = encrypt_text(raw)
    agent.installed = False
    db.session.add(agent)
    db.session.flush()
    return agent


def set_server_agent_token(server, token=None):
    agent = ensure_server_agent(server)
    raw = token or generate_agent_token()
    agent.token_hash = hash_agent_token(raw)
    agent.token_ciphertext = encrypt_text(raw)
    agent.installed = False
    agent.version = None
    agent.last_seen_at = None
    agent.hostname = None
    agent.install_dir = None
    agent.agent_path = None
    agent.config_path = None
    return raw


def get_server_agent_token(agent_or_server):
    agent = agent_or_server.agent if isinstance(agent_or_server, Server) else agent_or_server
    if not agent or not agent.token_ciphertext:
        return None
    return decrypt_text(agent.token_ciphertext)


def server_agent_is_online(agent, server=None):
    if not agent or not agent.last_seen_at:
        return False
    interval = 30
    if server is not None:
        intervals = [item.rule.interval_seconds for item in server.systems if item.rule]
        if intervals:
            interval = max(intervals)
    timeout = max(90, interval * 2 + 30)
    return (utcnow() - ensure_utc(agent.last_seen_at)).total_seconds() <= timeout


def server_agent_info(server):
    latest = current_app.config["AGENT_LATEST_VERSION"]
    agent = server.agent
    if agent and (agent.installed or agent.last_seen_at):
        result = {
            "installed": bool(agent.installed),
            "version": agent.version,
            "latest_version": latest,
            "update_available": bool(agent.version and agent_update_available(agent.version)),
            "online": server_agent_is_online(agent, server),
            "last_seen_at": agent.last_seen_at,
            "hostname": agent.hostname,
            "scope": "server",
        }
        result.update(_agent_location_info(server, agent))
        return result
    legacy = [item for item in server.systems if item.agent_installed or item.agent_last_seen_at]
    if legacy:
        latest_seen_system = max(
            legacy,
            key=lambda item: ensure_utc(item.agent_last_seen_at) if item.agent_last_seen_at else utcnow(),
        )
        version = latest_seen_system.agent_version
        result = {
            "installed": True,
            "version": version,
            "latest_version": latest,
            "update_available": bool(version and agent_update_available(version)),
            "online": any(agent_is_online(item) for item in legacy),
            "last_seen_at": latest_seen_system.agent_last_seen_at,
            "hostname": latest_seen_system.agent_hostname,
            "scope": "legacy",
        }
        result.update(_agent_location_info(server))
        return result
    result = {
        "installed": False,
        "version": None,
        "latest_version": latest,
        "update_available": False,
        "online": False,
        "last_seen_at": None,
        "hostname": None,
        "scope": "server",
    }
    result.update(_agent_location_info(server))
    return result


def mark_server_agent_heartbeat(agent, payload, now=None):
    clock = now or utcnow()
    version = str(payload.get("version") or "").strip()[:40]
    if not version:
        raise ValueError("检测程序版本不能为空")
    agent.installed = True
    agent.version = version
    agent.last_seen_at = clock
    agent.hostname = str(payload.get("hostname") or "").strip()[:200] or None
    for field in ("install_dir", "agent_path", "config_path"):
        value = str(payload.get(field) or "").strip()
        if value:
            setattr(agent, field, value[:1000])
    server = agent.server
    if server and server.connection_type == "agent":
        server.status = "agent_online"
        server.last_checked_at = clock
        server.last_error = None
    return agent


def _setup_commands(base, token):
    return {
        "server_url": base,
        "token": token,
        "download_url": f"{base}/api/agent/source",
        "install_script_url": f"{base}/api/agent/install.sh",
        "windows_install_script_url": f"{base}/api/agent/install.ps1",
        "latest_version": current_app.config["AGENT_LATEST_VERSION"],
        "linux_command": (
            f'curl -fsSL "{base}/api/agent/install.sh" | sudo bash -s -- '
            f'--server-url "{base}" --token "{token}"'
        ),
        "windows_command": (
            f'Invoke-WebRequest -Uri "{base}/api/agent/install.ps1" -OutFile "$env:TEMP\\install-agent.ps1"; '
            f'powershell -ExecutionPolicy Bypass -File "$env:TEMP\\install-agent.ps1" '
            f'-ServerUrl "{base}" -Token "{token}"'
        ),
    }


def build_server_agent_setup(server, base_url):
    base = (base_url or "").rstrip("/")
    agent = ensure_server_agent(server)
    token = get_server_agent_token(agent)
    if not token:
        return None
    systems = MonitoredSystem.query.filter_by(server_id=server.id).all()
    enabled_count = sum(1 for item in systems if item.rule and item.rule.enabled)
    data = _setup_commands(base, token)
    location = _agent_location_info(server, agent)
    data.update({
        "agent_scope": "server",
        "server_id": server.id,
        "server_name": server.name,
        "config_path": location["config_path"],
        "systems_count": len(systems),
        "enabled_systems_count": enabled_count,
    })
    return data
