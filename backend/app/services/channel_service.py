from flask import current_app
from ..models import Server
from ..utils import utcnow


def build_alert_body(alert):
    system = alert.system
    lines = [
        f"告警编号：{alert.alert_code}",
        f"业务系统：{system.name if system else '-'}",
        f"服务器：{system.server.name + ' (' + system.server.ip_address + ')' if system and system.server else '-'}",
        f"部署路径：{system.deployment_path if system else '-'}",
        f"告警类型：{alert.title}",
        f"告警级别：{alert.severity}",
        f"发现时间：{alert.created_at.isoformat() if alert.created_at else '-'}",
        "",
        alert.message,
    ]
    return "\n".join(lines)


def channel_configuration():
    email_recipients = [
        item.strip()
        for item in current_app.config.get("ALERT_EMAIL_RECIPIENTS", "").replace(";", ",").split(",")
        if item.strip()
    ]
    email_configured = bool(
        current_app.config.get("SMTP_HOST")
        and (current_app.config.get("SMTP_FROM") or current_app.config.get("SMTP_USERNAME"))
        and email_recipients
    )
    teams_configured = bool(current_app.config.get("TEAMS_WEBHOOK_URL"))
    return {
        "email": {
            "configured": email_configured,
            "recipients": email_recipients,
            "host": current_app.config.get("SMTP_HOST") or None,
        },
        "teams": {
            "configured": teams_configured,
        },
    }