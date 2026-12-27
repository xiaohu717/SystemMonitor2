import smtplib
import time
from email.message import EmailMessage

import requests
from flask import current_app

from ..constants import NOTIFICATION_CHANNELS
from ..extensions import db
from ..models import Notification
from ..utils import utcnow
from .channel_service import build_alert_body, channel_configuration


def _split_recipients(value):
    return [
        item.strip()
        for item in str(value or "").replace(";", ",").split(",")
        if item.strip()
    ]


def _log(channel, subject, body, recipient, status, provider_response=None, error_message=None, alert=None, system_id=None):
    record = Notification(
        alert_id=alert.id if alert else None,
        system_id=system_id or (alert.system_id if alert else None),
        channel=channel,
        recipient=recipient,
        subject=subject,
        body=body,
        status=status,
        provider_response=provider_response,
        error_message=error_message,
        sent_at=utcnow() if status == "sent" else None,
    )
    db.session.add(record)
    db.session.flush()
    return record


def _send_email(subject, body, recipient, alert=None, system_id=None):
    host = current_app.config.get("SMTP_HOST", "")
    sender = current_app.config.get("SMTP_FROM") or current_app.config.get("SMTP_USERNAME")
    if not host or not sender:
        return _log(
            "email", subject, body, recipient, "skipped", error_message="未配置 SMTP_HOST 或发件人地址",
            alert=alert, system_id=system_id,
        )
    if not recipient:
        return _log("email", subject, body, "", "skipped", error_message="未配置告警收件人", alert=alert, system_id=system_id)

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content(body)
    port = int(current_app.config.get("SMTP_PORT", 587))
    timeout = 8
    try:
        if current_app.config.get("SMTP_USE_SSL"):
            client = smtplib.SMTP_SSL(host, port, timeout=timeout)
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        with client:
            if current_app.config.get("SMTP_USE_TLS") and not current_app.config.get("SMTP_USE_SSL"):
                client.starttls()
            username = current_app.config.get("SMTP_USERNAME")
            password = current_app.config.get("SMTP_PASSWORD")
            if username:
                client.login(username, password)
            client.send_message(message)
        return _log("email", subject, body, recipient, "sent", provider_response="SMTP accepted", alert=alert, system_id=system_id)
    except Exception as exc:  # notification failures must never roll back detection
        return _log("email", subject, body, recipient, "failed", error_message=str(exc)[:1000], alert=alert, system_id=system_id)


def _send_teams(subject, body, alert=None, system_id=None):
    webhook = current_app.config.get("TEAMS_WEBHOOK_URL", "")
    if not webhook:
        return _log(
            "teams", subject, body, "Microsoft Teams Webhook", "skipped",
            error_message="未配置 TEAMS_WEBHOOK_URL", alert=alert, system_id=system_id,
        )
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "summary": subject,
        "themeColor": "C0392B",
        "title": subject,
        "text": body.replace("\n", "\n\n"),
    }
    try:
        response = requests.post(webhook, json=payload, timeout=8)
        if 200 <= response.status_code < 300:
            return _log(
                "teams", subject, body, "Microsoft Teams Webhook", "sent",
                provider_response=f"HTTP {response.status_code}", alert=alert, system_id=system_id,
            )
        return _log(
            "teams", subject, body, "Microsoft Teams Webhook", "failed",
            provider_response=f"HTTP {response.status_code}",
            error_message=response.text[:1000], alert=alert, system_id=system_id,
        )
    except Exception as exc:
        return _log(
            "teams", subject, body, "Microsoft Teams Webhook", "failed",
            error_message=str(exc)[:1000], alert=alert, system_id=system_id,
        )


def notify_alert(alert):
    subject = f"[{alert.severity.upper()}] {alert.title} - {alert.system.name if alert.system else ''}"
    body = build_alert_body(alert)
    recipients = _split_recipients(current_app.config.get("ALERT_EMAIL_RECIPIENTS", ""))
    records = []
    if recipients:
        for recipient in recipients:
            records.append(_send_email(subject, body, recipient, alert=alert))
    else:
        records.append(_send_email(subject, body, "", alert=alert))
    records.append(_send_teams(subject, body, alert=alert))
    return records


def send_test_notification(channel, recipient=None):
    if channel not in NOTIFICATION_CHANNELS:
        raise ValueError("不支持的通知渠道")
    subject = "系统更新监控平台 - 通知渠道测试"
    body = (
        "这是一条来自系统更新监控平台的测试通知。\n"
        "如果您收到此消息，说明通知渠道配置可用。\n"
        f"发送时间：{utcnow().isoformat()}"
    )
    if channel == "email":
        target = recipient or (_split_recipients(current_app.config.get("ALERT_EMAIL_RECIPIENTS", "")) or [""])[0]
        return _send_email(subject, body, target)
    return _send_teams(subject, body)


def notification_channels():
    return channel_configuration()