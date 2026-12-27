import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


def _fernet():
    configured = current_app.config.get("CREDENTIAL_ENCRYPTION_KEY", "").strip()
    if configured:
        key = configured.encode("utf-8")
    else:
        digest = hashlib.sha256(current_app.config["SECRET_KEY"].encode("utf-8")).digest()
        key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_json(data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return _fernet().encrypt(payload).decode("utf-8")


def decrypt_json(token):
    if not token:
        return {}
    try:
        payload = _fernet().decrypt(token.encode("utf-8"))
    except (InvalidToken, ValueError) as exc:
        raise ValueError("无法解密凭据，请检查 CREDENTIAL_ENCRYPTION_KEY 是否与写入时一致") from exc
    return json.loads(payload.decode("utf-8"))


def encrypt_text(value):
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_text(token):
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("无法解密敏感配置，请检查 CREDENTIAL_ENCRYPTION_KEY") from exc