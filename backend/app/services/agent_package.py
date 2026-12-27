import io
import json
import zipfile
from pathlib import Path

from .agent_service import build_server_agent_setup


AGENT_DIR = Path(__file__).resolve().parents[3] / "agent"


def _zip_info(name: str, mode: int = 0o644) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(2025, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = (mode & 0xFFFF) << 16
    return info


def _install_cmd() -> str:
    return "\r\n".join([
        "@echo off",
        "setlocal",
        'cd /d "%~dp0"',
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_windows.ps1"',
        "if errorlevel 1 (",
        "  echo.",
        "  echo Installation failed. Check the error above.",
        "  pause",
        "  exit /b %errorlevel%",
        ")",
        "echo.",
        "echo Installation completed.",
        "pause",
        "",
    ])


def _readme(server_name: str, version: str) -> str:
    return f'''SystemMonitor 免配置检测代理安装包

服务器：{server_name}
Agent 版本：{version}

服务端地址和检测令牌已经写入 config.json，无需手动配置。

Windows：
  1. 解压整个压缩包；
  2. 双击 install.cmd；
  3. 也可以在解压目录执行：
     powershell -ExecutionPolicy Bypass -File .\\install_windows.ps1

  默认安装到 %LOCALAPPDATA%\\SystemMonitor，不需要管理员权限。

Linux：
  cd 到解压目录后执行：
     bash install_linux.sh

  有 root 权限时安装到 /opt/systemmonitor-agent；
  没有 root 权限时安装到 ~/.local/share/systemmonitor-agent。

注意：
  config.json 中包含检测令牌，请勿发送给无关人员。
  如果令牌被轮换，需要重新下载安装包。
'''


def build_server_agent_package(server, base_url: str) -> tuple[bytes, str]:
    setup = build_server_agent_setup(server, base_url)
    if not setup:
        raise ValueError("检测代理令牌不可用，请重新生成安装令牌")

    root = "systemmonitor-agent"
    config = json.dumps(
        {
            "server_url": setup["server_url"].rstrip("/"),
            "token": setup["token"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    files = {
        f"{root}/config.json": (config, 0o600),
        f"{root}/systemmonitor_agent.py": ((AGENT_DIR / "systemmonitor_agent.py").read_bytes(), 0o644),
        f"{root}/install_windows.ps1": ((AGENT_DIR / "install_windows.ps1").read_bytes(), 0o644),
        f"{root}/install_linux.sh": ((AGENT_DIR / "install_linux.sh").read_bytes(), 0o755),
        f"{root}/install.cmd": (_install_cmd().encode("ascii"), 0o644),
        f"{root}/README.txt": (_readme(server.name, setup["latest_version"]).encode("utf-8"), 0o644),
    }

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, (data, mode) in files.items():
            archive.writestr(_zip_info(name, mode), data)

    filename = f"systemmonitor-agent-server-{server.id}.zip"
    return buffer.getvalue(), filename
