import importlib.util
from pathlib import Path
from urllib.request import ProxyHandler, build_opener


def _load_agent_module():
    path = Path(__file__).resolve().parents[2] / "agent" / "systemmonitor_agent.py"
    spec = importlib.util.spec_from_file_location("systemmonitor_agent_under_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_local_agent_setup_uses_loopback_url(client, app):
    created = client.post("/api/servers", json={
        "name": "LOCAL-URL-SERVER",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    assert created.status_code == 201, created.get_json()
    server_id = created.get_json()["server"]["id"]

    app.config["LOCAL_AGENT_BASE_URL"] = ""
    app.config["PUBLIC_BASE_URL"] = "https://monitor.example.com"
    setup = client.get(
        f"/api/servers/{server_id}/agent-setup",
        headers={"Host": "192.168.100.50:5000"},
    )
    assert setup.status_code == 200, setup.get_json()
    data = setup.get_json()["agent_setup"]
    assert data["server_url"] == "http://127.0.0.1:5000"
    assert "http://127.0.0.1:5000/api/agent/install.ps1" in data["windows_command"]

    app.config["LOCAL_AGENT_BASE_URL"] = "http://127.0.0.1:5100"
    overridden = client.get(f"/api/servers/{server_id}/agent-setup").get_json()["agent_setup"]
    assert overridden["server_url"] == "http://127.0.0.1:5100"


def test_remote_agent_setup_still_uses_public_base_url(client, app):
    created = client.post("/api/servers", json={
        "name": "REMOTE-URL-SERVER",
        "ip_address": "10.20.1.15",
        "os_type": "linux",
        "connection_type": "agent",
    })
    assert created.status_code == 201, created.get_json()
    server_id = created.get_json()["server"]["id"]

    app.config["PUBLIC_BASE_URL"] = "https://monitor.example.com"
    setup = client.get(f"/api/servers/{server_id}/agent-setup")
    assert setup.status_code == 200, setup.get_json()
    assert setup.get_json()["agent_setup"]["server_url"] == "https://monitor.example.com"


def test_agent_loopback_urls_bypass_system_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")

    agent = _load_agent_module()
    assert agent.is_loopback_url("http://127.0.0.1:5000/api/agent/heartbeat")
    assert agent.is_loopback_url("http://localhost:5000/api/agent/heartbeat")
    assert agent.is_loopback_url("http://[::1]:5000/api/agent/heartbeat")
    assert not agent.is_loopback_url("http://10.20.1.10:5000/api/agent/heartbeat")

    default_opener = build_opener()
    assert any(isinstance(item, ProxyHandler) for item in default_opener.handlers)

    opener = agent.build_request_opener("http://127.0.0.1:5000/api/agent/heartbeat")
    assert not any(isinstance(item, ProxyHandler) for item in opener.handlers)

def test_windows_install_script_is_served_with_utf8_bom(client):
    response = client.get("/api/agent/install.ps1")
    assert response.status_code == 200
    assert response.data.startswith(b"\xef\xbb\xbf")

def test_windows_install_script_defaults_to_non_admin_user_mode():
    path = Path(__file__).resolve().parents[2] / "agent" / "install_windows.ps1"
    script = path.read_text(encoding="utf-8-sig")
    assert 'throw "远程服务器模式需要管理员' not in script
    assert "$useSystemMode = $SystemMode -and (-not $LocalMode)" in script
    assert "if (-not $useSystemMode)" in script
    assert '$InstallDir = Join-Path $env:LOCALAPPDATA "SystemMonitor"' in script
    assert "当前用户模式（无需管理员权限）" in script

