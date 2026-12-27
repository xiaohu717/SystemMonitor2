from sqlalchemy import inspect, text

from ..extensions import db


def ensure_schema_extensions():
    """Add new nullable columns to existing databases without a full migration tool."""
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    changed = False
    if "server_agents" in tables:
        columns = {column["name"] for column in inspector.get_columns("server_agents")}
        for name in ("install_dir", "agent_path", "config_path"):
            if name not in columns:
                db.session.execute(text(f"ALTER TABLE server_agents ADD COLUMN {name} VARCHAR(1000)"))
                changed = True
    if "approved_changes" in tables:
        columns = {column["name"] for column in inspector.get_columns("approved_changes")}
        if "deployment_path" not in columns:
            db.session.execute(text("ALTER TABLE approved_changes ADD COLUMN deployment_path VARCHAR(1000)"))
            changed = True
    if "monitor_rules" in tables:
        columns = {column["name"] for column in inspector.get_columns("monitor_rules")}
        if "scope_version" not in columns:
            db.session.execute(text("ALTER TABLE monitor_rules ADD COLUMN scope_version VARCHAR(64)"))
            changed = True
        if "scope_changed_at" not in columns:
            db.session.execute(text("ALTER TABLE monitor_rules ADD COLUMN scope_changed_at TIMESTAMP WITH TIME ZONE"))
            changed = True
    if "scans" in tables:
        columns = {column["name"] for column in inspector.get_columns("scans")}
        if "scope_version" not in columns:
            db.session.execute(text("ALTER TABLE scans ADD COLUMN scope_version VARCHAR(64)"))
            changed = True
    if changed:
        db.session.commit()
