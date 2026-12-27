import ctypes
import os
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from ..crypto import decrypt_json


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_uint32),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _blob_from_bytes(data):
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    return blob, buffer


def protect_windows_password(password):
    """Encrypt a password with Windows DPAPI for the current Windows user."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI 仅在 Windows 上可用")
    raw = str(password).encode("utf-16-le")
    input_blob, input_buffer = _blob_from_bytes(raw)
    output_blob = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(output_blob),
    ):
        raise ctypes.WinError()
    try:
        encrypted = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return encrypted.hex().upper()
    finally:
        if output_blob.pbData:
            kernel32.LocalFree(output_blob.pbData)


def unprotect_windows_password(encrypted_hex):
    """Decrypt a DPAPI-hex password for tests/verification only."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI 仅在 Windows 上可用")
    encrypted = bytes.fromhex(str(encrypted_hex))
    input_blob, input_buffer = _blob_from_bytes(encrypted)
    output_blob = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(output_blob),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData).decode("utf-16-le")
    finally:
        if output_blob.pbData:
            kernel32.LocalFree(output_blob.pbData)


def rdp_address(server):
    host = str(server.ip_address or "").strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{host}:{server.port or 3389}"


def _stored_password(server):
    if not getattr(server, "credential_ciphertext", None):
        return ""
    try:
        credentials = decrypt_json(server.credential_ciphertext)
    except ValueError:
        return ""
    return str(credentials.get("password") or "")


def build_rdp_file_content(server, password=None):
    lines = [
        f"full address:s:{rdp_address(server)}",
        f"username:s:{server.username or ''}",
    ]
    if password:
        lines.extend([
            "prompt for credentials:i:0",
            "promptcredentialonce:i:0",
            f"password 51:b:{protect_windows_password(password)}",
        ])
    else:
        lines.extend([
            "prompt for credentials:i:1",
            "promptcredentialonce:i:1",
        ])
    lines.extend([
        "authentication level:i:2",
        "enablecredsspsupport:i:1",
        "administrative session:i:0",
        "screen mode id:i:2",
        "use multimon:i:1",
        "audiomode:i:0",
        "redirectclipboard:i:1",
        "redirectprinters:i:0",
        "redirectcomports:i:0",
        "redirectsmartcards:i:0",
        "autoreconnection enabled:i:1",
        "bitmapcachepersistenable:i:1",
    ])
    return "\r\n".join(lines) + "\r\n"


def safe_rdp_filename(server):
    raw = str(server.name or f"server-{server.id}")
    cleaned = "".join(char if char.isalnum() or char in "-_." else "_" for char in raw).strip("._")
    return f"{cleaned or f'server-{server.id}'}.rdp"


def _remove_launch_file(path, process):
    try:
        if hasattr(process, "wait"):
            process.wait()
    finally:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def launch_rdp_session(server):
    """Open a real Windows RDP session, using the stored password via user-scoped DPAPI."""
    if os.name != "nt":
        raise RuntimeError("当前后端不是 Windows 桌面环境，无法直接打开 mstsc；请下载 RDP 文件后使用 Windows 远程桌面打开")

    password = _stored_password(server)
    temp_dir = Path(tempfile.gettempdir())
    target = temp_dir / f"SystemMonitor-{server.id}-{uuid.uuid4().hex[:10]}.rdp"
    target.write_text(build_rdp_file_content(server, password=password), encoding="utf-16")
    try:
        process = subprocess.Popen(["mstsc.exe", str(target)], close_fds=True)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    threading.Thread(target=_remove_launch_file, args=(target, process), daemon=True).start()
    return {"path": str(target), "pid": process.pid, "address": rdp_address(server), "auto_login": bool(password)}
