import os
from pathlib import Path

from app.crypto import decrypt_json
from app.extensions import db
from app.models import Server


def _create_rdp_server(client, name="WIN-RDP-01"):
    return client.post("/api/servers", json={
        "name": name,
        "ip_address": "10.20.30.40",
        "os_type": "windows",
        "connection_type": "rdp",
        "username": r"DOMAIN\monitor",
        "password": "RdpSecret!123",
        "description": "Windows RDP server",
    })


def test_rdp_server_requires_windows_and_encrypts_credentials(client, app):
    response = _create_rdp_server(client)
    assert response.status_code == 201, response.get_json()
    data = response.get_json()["server"]
    assert data["connection_type"] == "rdp"
    assert data["connection_label"] == "RDP（Windows 远程桌面）"
    assert data["port"] == 3389
    assert data["username"] == r"DOMAIN\monitor"
    assert data["auth_type"] == "password"
    assert data["has_credentials"] is True
    assert data["credential_hint"] == "RDP 密码已加密保存"
    assert "RdpSecret!123" not in response.get_data(as_text=True)

    with app.app_context():
        server = db.session.get(Server, data["id"])
        secret = decrypt_json(server.credential_ciphertext)
        assert secret["password"] == "RdpSecret!123"
        assert "RdpSecret!123" not in server.credential_ciphertext

    linux = client.post("/api/servers", json={
        "name": "LINUX-RDP-INVALID",
        "ip_address": "10.20.30.41",
        "os_type": "linux",
        "connection_type": "rdp",
        "username": "monitor",
        "password": "secret",
    })
    assert linux.status_code == 400
    assert "仅支持 Windows" in linux.get_json()["message"]


def test_rdp_connection_test_checks_tcp_port(client, monkeypatch):
    server_id = _create_rdp_server(client, "WIN-RDP-PROBE").get_json()["server"]["id"]
    calls = {}

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_create_connection(address, timeout):
        calls["address"] = address
        calls["timeout"] = timeout
        return FakeConnection()

    monkeypatch.setattr("app.services.connection.socket.create_connection", fake_create_connection)
    response = client.post(f"/api/servers/{server_id}/test")
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["result"]["success"] is True
    assert payload["result"]["status"] == "online"
    assert "RDP 端口连接正常" in payload["result"]["message"]
    assert payload["server"]["status"] == "online"
    assert calls["address"] == ("10.20.30.40", 3389)


def test_rdp_mode_does_not_claim_remote_command_support(client):
    server_id = _create_rdp_server(client, "WIN-RDP-NO-COMMAND").get_json()["server"]["id"]
    created = client.post("/api/systems", json={
        "name": "RDPBusinessSystem",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": server_id,
        "deployment_path": r"C:\Apps\Demo",
    })
    assert created.status_code == 201, created.get_json()
    system_id = created.get_json()["system"]["id"]

    setup = client.get(f"/api/systems/{system_id}/agent-setup").get_json()
    assert setup["connection_type"] == "rdp"
    assert setup["can_remote_install"] is False

    deploy = client.post(f"/api/servers/{server_id}/deploy-agent")
    assert deploy.status_code == 400
    assert "RDP" in deploy.get_json()["message"]

    validate = client.post(f"/api/systems/{system_id}/validate-path")
    assert validate.status_code == 400
    assert "RDP" in validate.get_json()["message"]


def test_rdp_file_download_contains_target_and_username_without_password(client):
    server_id = _create_rdp_server(client, "WIN-RDP-FILE").get_json()["server"]["id"]
    response = client.get(f"/api/servers/{server_id}/rdp-file")
    assert response.status_code == 200
    assert response.mimetype == "application/x-rdp"
    assert "WIN-RDP-FILE.rdp" in response.headers["Content-Disposition"]
    content = response.data.decode("utf-16")
    assert "full address:s:10.20.30.40:3389" in content
    assert r"username:s:DOMAIN\monitor" in content
    assert "prompt for credentials:i:1" in content
    assert "RdpSecret!123" not in content


def test_open_rdp_endpoint_launches_mstsc_with_generated_file(client, monkeypatch):
    server_id = _create_rdp_server(client, "WIN-RDP-LAUNCH").get_json()["server"]["id"]
    captured = {}

    class FakeProcess:
        pid = 43210

    def fake_popen(args, **kwargs):
        path = Path(args[1])
        captured["args"] = args
        captured["path"] = path
        captured["content"] = path.read_text(encoding="utf-16")
        captured["exists"] = path.exists()
        return FakeProcess()

    if os.name != "nt":
        monkeypatch.setattr("app.services.rdp_launcher.os.name", "nt")
    monkeypatch.setattr("app.services.rdp_launcher.subprocess.Popen", fake_popen)
    response = client.post(f"/api/servers/{server_id}/open-rdp")
    assert response.status_code == 200, response.get_json()
    payload = response.get_json()
    assert payload["launched"] is True
    assert payload["auto_login"] is True
    assert payload["address"] == "10.20.30.40:3389"
    assert captured["args"][0] == "mstsc.exe"
    assert captured["exists"] is True
    assert "full address:s:10.20.30.40:3389" in captured["content"]
    assert "prompt for credentials:i:0" in captured["content"]
    assert "password 51:b:" in captured["content"]
    assert "RdpSecret!123" not in captured["content"]
    if os.name == "nt":
        from app.services.rdp_launcher import unprotect_windows_password
        password_line = next(line for line in captured["content"].splitlines() if line.startswith("password 51:b:"))
        encrypted_hex = password_line.split("password 51:b:", 1)[1]
        assert unprotect_windows_password(encrypted_hex) == "RdpSecret!123"
    captured["path"].unlink(missing_ok=True)


def test_dpapi_password_roundtrip_on_windows():
    if os.name != "nt":
        return
    from app.services.rdp_launcher import protect_windows_password, unprotect_windows_password
    encrypted = protect_windows_password("RdpSecret!123")
    assert "RdpSecret!123" not in encrypted
    assert unprotect_windows_password(encrypted) == "RdpSecret!123"
