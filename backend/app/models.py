from sqlalchemy import Index

from .extensions import db
from .utils import utcnow

# Greenplum 要求 PRIMARY KEY / UNIQUE 约束包含表的分布键。平台各表默认按主键
# id 哈希分布，因此业务唯一性由 API 层校验，数据库使用普通索引以保证查询性能。


class TimestampMixin:
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Server(TimestampMixin, db.Model):
    __tablename__ = "servers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    ip_address = db.Column(db.String(64), nullable=False)
    os_type = db.Column(db.String(20), nullable=False)
    connection_type = db.Column(db.String(20), nullable=False, default="ssh")
    port = db.Column(db.Integer)
    username = db.Column(db.String(120))
    auth_type = db.Column(db.String(30), nullable=False, default="password")
    credential_ciphertext = db.Column(db.Text)
    credential_hint = db.Column(db.String(120))
    status = db.Column(db.String(30), nullable=False, default="unchecked")
    last_checked_at = db.Column(db.DateTime(timezone=True))
    last_error = db.Column(db.Text)
    description = db.Column(db.Text)

    systems = db.relationship("MonitoredSystem", back_populates="server", lazy="select")
    agent = db.relationship(
        "ServerAgent", back_populates="server", uselist=False, cascade="all, delete-orphan", single_parent=True
    )


class ServerAgent(TimestampMixin, db.Model):
    __tablename__ = "server_agents"

    id = db.Column(db.Integer, primary_key=True)
    server_id = db.Column(db.Integer, db.ForeignKey("servers.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), index=True)
    token_ciphertext = db.Column(db.Text)
    installed = db.Column(db.Boolean, nullable=False, default=False)
    version = db.Column(db.String(40))
    last_seen_at = db.Column(db.DateTime(timezone=True))
    hostname = db.Column(db.String(200))
    install_dir = db.Column(db.String(1000))
    agent_path = db.Column(db.String(1000))
    config_path = db.Column(db.String(1000))

    server = db.relationship("Server", back_populates="agent")


class MonitoredSystem(TimestampMixin, db.Model):
    __tablename__ = "monitored_systems"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, index=True)
    owner = db.Column(db.String(120), nullable=False)
    environment = db.Column(db.String(40), nullable=False, default="production")
    language = db.Column(db.String(80), nullable=False)
    server_id = db.Column(db.Integer, db.ForeignKey("servers.id", ondelete="RESTRICT"), nullable=False, index=True)
    deployment_path = db.Column(db.String(1000), nullable=False)
    description = db.Column(db.Text)

    agent_token_hash = db.Column(db.String(64), index=True)
    agent_token_ciphertext = db.Column(db.Text)
    agent_installed = db.Column(db.Boolean, nullable=False, default=False)
    agent_version = db.Column(db.String(40))
    agent_last_seen_at = db.Column(db.DateTime(timezone=True))
    agent_hostname = db.Column(db.String(200))

    path_valid = db.Column(db.Boolean)
    path_checked_at = db.Column(db.DateTime(timezone=True))
    path_validation_message = db.Column(db.Text)

    latest_fingerprint = db.Column(db.String(64))
    last_scan_at = db.Column(db.DateTime(timezone=True))
    last_success_at = db.Column(db.DateTime(timezone=True))

    server = db.relationship("Server", back_populates="systems")
    rule = db.relationship(
        "MonitorRule", back_populates="system", uselist=False, cascade="all, delete-orphan", single_parent=True
    )
    scans = db.relationship("Scan", back_populates="system", cascade="all, delete-orphan", lazy="select")
    sessions = db.relationship("ChangeSession", back_populates="system", cascade="all, delete-orphan", lazy="select")
    approvals = db.relationship("ApprovedChange", back_populates="system", cascade="all, delete-orphan", lazy="select")
    alerts = db.relationship("Alert", back_populates="system", cascade="all, delete-orphan", lazy="select")


class LanguageRule(TimestampMixin, db.Model):
    __tablename__ = "language_rules"

    id = db.Column(db.Integer, primary_key=True)
    language_key = db.Column(db.String(80), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    include_patterns = db.Column(db.JSON, nullable=False, default=list)
    exclude_patterns = db.Column(db.JSON, nullable=False, default=list)
    interval_seconds = db.Column(db.Integer, nullable=False, default=300)
    stable_checks = db.Column(db.Integer, nullable=False, default=3)
    session_window_minutes = db.Column(db.Integer, nullable=False, default=30)
    builtin = db.Column(db.Boolean, nullable=False, default=False)


class MonitorRule(TimestampMixin, db.Model):
    __tablename__ = "monitor_rules"

    id = db.Column(db.Integer, primary_key=True)
    system_id = db.Column(
        db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True
    )
    include_patterns = db.Column(db.JSON, nullable=False, default=list)
    exclude_patterns = db.Column(db.JSON, nullable=False, default=list)
    interval_seconds = db.Column(db.Integer, nullable=False, default=300)
    stable_checks = db.Column(db.Integer, nullable=False, default=3)
    session_window_minutes = db.Column(db.Integer, nullable=False, default=30)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    last_run_at = db.Column(db.DateTime(timezone=True))
    scope_version = db.Column(db.String(64))
    scope_changed_at = db.Column(db.DateTime(timezone=True))

    system = db.relationship("MonitoredSystem", back_populates="rule")


class Scan(db.Model):
    __tablename__ = "scans"

    id = db.Column(db.Integer, primary_key=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False)
    trigger_type = db.Column(db.String(20), nullable=False, default="agent")
    started_at = db.Column(db.DateTime(timezone=True))
    completed_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    duration_ms = db.Column(db.Integer)
    fingerprint = db.Column(db.String(64))
    file_count = db.Column(db.Integer, nullable=False, default=0)
    total_size = db.Column(db.BigInteger, nullable=False, default=0)
    added_count = db.Column(db.Integer, nullable=False, default=0)
    modified_count = db.Column(db.Integer, nullable=False, default=0)
    deleted_count = db.Column(db.Integer, nullable=False, default=0)
    is_baseline = db.Column(db.Boolean, nullable=False, default=False)
    agent_version = db.Column(db.String(40))
    scope_version = db.Column(db.String(64))
    error_message = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    system = db.relationship("MonitoredSystem", back_populates="scans")
    files = db.relationship("ScanFile", back_populates="scan", cascade="all, delete-orphan", lazy="select")
    events = db.relationship("ChangeEvent", back_populates="scan", lazy="select")


class ScanFile(db.Model):
    __tablename__ = "scan_files"
    __table_args__ = (Index("ix_scan_file_scan_path", "scan_id", "relative_path"),)

    id = db.Column(db.Integer, primary_key=True)
    scan_id = db.Column(db.Integer, db.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(500), nullable=False)
    relative_path = db.Column(db.String(1000), nullable=False)
    size = db.Column(db.BigInteger, nullable=False, default=0)
    modified_at = db.Column(db.DateTime(timezone=True))
    sha256 = db.Column(db.String(64), nullable=False)
    change_type = db.Column(db.String(20), nullable=False, default="unchanged")
    collected_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    scan = db.relationship("Scan", back_populates="files")


class ChangeSession(TimestampMixin, db.Model):
    __tablename__ = "change_sessions"

    id = db.Column(db.Integer, primary_key=True)
    session_code = db.Column(db.String(40), nullable=False, index=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    authorization_status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    last_change_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    stabilized_at = db.Column(db.DateTime(timezone=True))
    stable_run_count = db.Column(db.Integer, nullable=False, default=0)
    change_count = db.Column(db.Integer, nullable=False, default=0)
    added_count = db.Column(db.Integer, nullable=False, default=0)
    modified_count = db.Column(db.Integer, nullable=False, default=0)
    deleted_count = db.Column(db.Integer, nullable=False, default=0)
    scan_count = db.Column(db.Integer, nullable=False, default=0)

    system = db.relationship("MonitoredSystem", back_populates="sessions")
    events = db.relationship(
        "ChangeEvent", back_populates="session", cascade="all, delete-orphan", order_by="ChangeEvent.detected_at"
    )
    alerts = db.relationship("Alert", back_populates="session", lazy="select")


class ChangeEvent(db.Model):
    __tablename__ = "change_events"
    __table_args__ = (
        Index("ix_change_event_system_detected", "system_id", "detected_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("change_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    scan_id = db.Column(db.Integer, db.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False, index=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True)
    relative_path = db.Column(db.String(1000), nullable=False)
    file_name = db.Column(db.String(500), nullable=False)
    change_type = db.Column(db.String(20), nullable=False)
    before_size = db.Column(db.BigInteger)
    after_size = db.Column(db.BigInteger)
    before_modified_at = db.Column(db.DateTime(timezone=True))
    after_modified_at = db.Column(db.DateTime(timezone=True))
    before_sha256 = db.Column(db.String(64))
    after_sha256 = db.Column(db.String(64))
    authorization_status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    authorization_note = db.Column(db.String(500))
    approved_change_id = db.Column(db.Integer, db.ForeignKey("approved_changes.id", ondelete="SET NULL"))
    detected_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    session = db.relationship("ChangeSession", back_populates="events")
    scan = db.relationship("Scan", back_populates="events")
    approved_change = db.relationship("ApprovedChange", back_populates="matched_events")


class ApprovedChange(TimestampMixin, db.Model):
    __tablename__ = "approved_changes"

    id = db.Column(db.Integer, primary_key=True)
    approval_code = db.Column(db.String(40), nullable=False, index=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(240), nullable=False)
    ticket_no = db.Column(db.String(120), nullable=False, index=True)
    description = db.Column(db.Text)
    approved_by = db.Column(db.String(120), nullable=False)
    deployment_path = db.Column(db.String(1000))
    expected_changes = db.Column(db.JSON, nullable=False, default=list)
    starts_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True))
    status = db.Column(db.String(20), nullable=False, default="active", index=True)

    system = db.relationship("MonitoredSystem", back_populates="approvals")
    matched_events = db.relationship("ChangeEvent", back_populates="approved_change", lazy="select")


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    alert_code = db.Column(db.String(40), nullable=False, index=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("change_sessions.id", ondelete="SET NULL"), index=True)
    scan_id = db.Column(db.Integer, db.ForeignKey("scans.id", ondelete="SET NULL"))
    alert_type = db.Column(db.String(40), nullable=False, index=True)
    severity = db.Column(db.String(20), nullable=False, default="high")
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    title = db.Column(db.String(300), nullable=False)
    message = db.Column(db.Text, nullable=False)
    handled_by = db.Column(db.String(120))
    handle_note = db.Column(db.Text)
    acknowledged_at = db.Column(db.DateTime(timezone=True))
    resolved_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    system = db.relationship("MonitoredSystem", back_populates="alerts")
    session = db.relationship("ChangeSession", back_populates="alerts")
    scan = db.relationship("Scan")
    notifications = db.relationship(
        "Notification", back_populates="alert", cascade="all, delete-orphan", lazy="select", order_by="Notification.id"
    )


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer, db.ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    system_id = db.Column(db.Integer, db.ForeignKey("monitored_systems.id", ondelete="CASCADE"), index=True)
    channel = db.Column(db.String(20), nullable=False, index=True)
    recipient = db.Column(db.String(500))
    subject = db.Column(db.String(500), nullable=False)
    body = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, index=True)
    provider_response = db.Column(db.Text)
    error_message = db.Column(db.Text)
    sent_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    alert = db.relationship("Alert", back_populates="notifications")
    system = db.relationship("MonitoredSystem")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.String(40), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    level = db.Column(db.String(20), nullable=False, default="info", index=True)
    module = db.Column(db.String(60), nullable=False, default="api", index=True)
    action = db.Column(db.String(200), nullable=False)
    method = db.Column(db.String(10), nullable=False, index=True)
    path = db.Column(db.String(1000), nullable=False, index=True)
    endpoint = db.Column(db.String(160))
    status_code = db.Column(db.Integer, nullable=False, index=True)
    duration_ms = db.Column(db.Integer)
    client_ip = db.Column(db.String(64))
    user_agent = db.Column(db.String(500))
    entity_id = db.Column(db.Integer, index=True)
    message = db.Column(db.Text)
    request_payload = db.Column(db.Text)
    response_payload = db.Column(db.Text)
    code_file = db.Column(db.String(500))
    code_function = db.Column(db.String(160))
    code_line = db.Column(db.Integer)
    error_message = db.Column(db.Text)
    traceback = db.Column(db.Text)
