import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    # Native runs may place .env in backend/ or project root; environment variables win.
    for env_file in (Path(__file__).resolve().parent / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if env_file.exists():
            load_dotenv(env_file, override=False)
except ImportError:  # pragma: no cover
    pass


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me-in-production")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://systemmonitor:systemmonitor@127.0.0.1:5432/systemmonitor",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}

    CREDENTIAL_ENCRYPTION_KEY = os.getenv("CREDENTIAL_ENCRYPTION_KEY", "LGDjiA-uGtnh2MhLwbIHz_rcKnQ1eDNAFzvHQxtARog=")
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")
    # Optional override for same-machine/local-agent installations. When empty,
    # local servers use http://127.0.0.1:<backend-port> automatically.
    LOCAL_AGENT_BASE_URL = os.getenv("LOCAL_AGENT_BASE_URL", "").strip()
    PORT = int(os.getenv("PORT", "5000"))
    SERVE_FRONTEND = os.getenv("SERVE_FRONTEND", "false").lower() in ("1", "true", "yes")

    AGENT_LATEST_VERSION = os.getenv("AGENT_LATEST_VERSION", "1.1.3")
    AGENT_HEARTBEAT_INTERVAL_SECONDS = int(os.getenv("AGENT_HEARTBEAT_INTERVAL_SECONDS", "30"))
    CONNECTION_TIMEOUT_SECONDS = int(os.getenv("CONNECTION_TIMEOUT_SECONDS", "8"))

    AUTO_CREATE_TABLES = os.getenv("AUTO_CREATE_TABLES", "false").lower() in ("1", "true", "yes")

    # Email notifications
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "")
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
    SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "false").lower() in ("1", "true", "yes")
    ALERT_EMAIL_RECIPIENTS = os.getenv("ALERT_EMAIL_RECIPIENTS", "")

    # Microsoft Teams incoming webhook
    TEAMS_WEBHOOK_URL = os.getenv("TEAMS_WEBHOOK_URL", "")

    JSON_SORT_KEYS = False
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    AUTO_CREATE_TABLES = True
    SECRET_KEY = "test-secret"
    SMTP_HOST = ""
    TEAMS_WEBHOOK_URL = ""
    ALERT_EMAIL_RECIPIENTS = ""