import io
import json
import zipfile
from pathlib import Path

from tests.helpers import create_agent_system


def _create_local_server(client):
    response = client.post("/api/servers", json={
        "name": "PACKAGE-LOCAL-SERVER",
        "ip_address": "127.0.0.1",
        "os_type": "windows",
        "connection_type": "local",
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()["server"]["id"]


def test_server_agent_package_is_ready_to_use(client, app):
    app.config["LOCAL_AGENT_BASE_URL"] = "http://127.0.0.1:5000"
    server_id = _create_local_server(client)

    response = client.get(f"/api/servers/{server_id}/agent-package")
    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    assert "attachment" in response.headers["Content-Disposition"]
    assert f"systemmonitor-agent-server-{server_id}.zip" in response.headers["Content-Disposition"]
    assert response.headers["Cache-Control"] == "no-store"

    setup = client.get(f"/api/servers/{server_id}/agent-setup").get_json()["agent_setup"]
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        names = set(archive.namelist())
        assert {
            "systemmonitor-agent/config.json",
            "systemmonitor-agent/systemmonitor_agent.py",
            "systemmonitor-agent/install_windows.ps1",
            "systemmonitor-agent/install_linux.sh",
            "systemmonitor-agent/install.cmd",
            "systemmonitor-agent/README.txt",
        }.issubset(names)

        config = json.loads(archive.read("systemmonitor-agent/config.json").decode("utf-8"))
        assert config == {
            "server_url": "http://127.0.0.1:5000",
            "token": setup["token"],
        }
        assert archive.read("systemmonitor-agent/install_windows.ps1").startswith(b"\xef\xbb\xbf")
        linux_script = archive.read("systemmonitor-agent/install_linux.sh")
        assert b'BUNDLED_CONFIG="$SCRIPT_DIR/config.json"' in linux_script
        assert b'systemmonitor_agent.py' in linux_script
        readme = archive.read("systemmonitor-agent/README.txt").decode("utf-8")
        assert "无需手动配置" in readme
        assert "install.cmd" in readme
        assert "install_linux.sh" in readme
        linux_info = archive.getinfo("systemmonitor-agent/install_linux.sh")
        assert (linux_info.external_attr >> 16) & 0o111


def test_system_agent_package_uses_server_level_token(client, app):
    app.config["LOCAL_AGENT_BASE_URL"] = "http://127.0.0.1:5000"
    ctx = create_agent_system(client, name="PackageSystem")
    response = client.get(f"/api/systems/{ctx['system_id']}/agent-package")
    assert response.status_code == 200
    setup = client.get(f"/api/systems/{ctx['system_id']}/agent-setup").get_json()["agent_setup"]
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        config = json.loads(archive.read("systemmonitor-agent/config.json").decode("utf-8"))
    assert config["token"] == setup["token"]
    assert config["server_url"] == setup["server_url"]


def test_windows_installer_reads_bundled_config_without_arguments():
    path = Path(__file__).resolve().parents[2] / "agent" / "install_windows.ps1"
    script = path.read_text(encoding="utf-8-sig")
    assert '[string]$ServerUrl = ""' in script
    assert '[string]$Token = ""' in script
    assert 'Join-Path $PSScriptRoot "config.json"' in script
    assert 'systemmonitor_agent.py' in script
    assert "已使用安装包内置的检测代理程序" in script
    assert "[Console]::OutputEncoding" in script
    assert "PYTHONIOENCODING" in script
    assert "chcp 65001" in script

def test_linux_installer_reads_bundled_config_without_arguments():
    path = Path(__file__).resolve().parents[2] / "agent" / "install_linux.sh"
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    script = raw.decode("utf-8")
    assert 'SCRIPT_DIR=' in script
    assert 'BUNDLED_CONFIG="$SCRIPT_DIR/config.json"' in script
    assert "systemmonitor_agent.py" in script
    assert "已使用安装包内置的检测代理程序" in script

