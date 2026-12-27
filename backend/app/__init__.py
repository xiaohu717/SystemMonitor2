import logging
import os
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory
from sqlalchemy.exc import IntegrityError

from config import Config
from .extensions import cors, db
from .utils import ApiError


def create_app(config_object=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_object:
        if isinstance(config_object, dict):
            app.config.update(config_object)
        else:
            app.config.from_object(config_object)

    db.init_app(app)
    origins = app.config.get("CORS_ORIGINS", "*")
    if isinstance(origins, str):
        origins = [item.strip() for item in origins.split(",") if item.strip()] or ["*"]
    cors.init_app(app, resources={r"/api/*": {"origins": origins}})

    from .services.audit import register_audit_hooks, set_audit_exception

    from .api.agent import bp as agent_bp
    from .api.alerts import bp as alerts_bp
    from .api.approvals import bp as approvals_bp
    from .api.changes import bp as changes_bp
    from .api.dashboard import bp as dashboard_bp
    from .api.language_rules import bp as language_rules_bp
    from .api.logs import bp as logs_bp
    from .api.notifications import bp as notifications_bp
    from .api.rules import bp as rules_bp
    from .api.servers import bp as servers_bp
    from .api.systems import bp as systems_bp

    app.register_blueprint(servers_bp, url_prefix="/api/servers")
    app.register_blueprint(systems_bp, url_prefix="/api/systems")
    app.register_blueprint(rules_bp, url_prefix="/api/rules")
    app.register_blueprint(language_rules_bp, url_prefix="/api/language-rules")
    app.register_blueprint(logs_bp, url_prefix="/api/logs")
    app.register_blueprint(agent_bp, url_prefix="/api/agent")
    app.register_blueprint(changes_bp, url_prefix="/api")
    app.register_blueprint(approvals_bp, url_prefix="/api/approvals")
    app.register_blueprint(alerts_bp, url_prefix="/api/alerts")
    app.register_blueprint(notifications_bp, url_prefix="/api/notifications")
    app.register_blueprint(dashboard_bp, url_prefix="/api/dashboard")

    @app.get("/api/health")
    def health():
        db.session.execute(db.text("SELECT 1"))
        return jsonify({"status": "ok", "service": "system-monitor-api"})

    @app.get("/api/constants")
    def constants():
        from . import constants as c

        return jsonify({
            "os_types": c.OS_TYPES,
            "connection_types": c.CONNECTION_TYPES,
            "auth_types": c.AUTH_TYPES,
            "environments": c.ENVIRONMENTS,
            "change_types": c.CHANGE_TYPES,
            "authorization_statuses": c.AUTHORIZATION_STATUSES,
            "session_statuses": c.SESSION_STATUSES,
            "alert_types": c.ALERT_TYPES,
            "alert_statuses": c.ALERT_STATUSES,
            "notification_channels": c.NOTIFICATION_CHANNELS,
        })

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def serve_frontend(path):
        if path.startswith("api/"):
            abort(404)
        if not app.config.get("SERVE_FRONTEND"):
            abort(404)
        dist_dir = (Path(app.root_path).resolve().parents[1] / "frontend" / "dist").resolve()
        index_file = dist_dir / "index.html"
        if not index_file.exists():
            return jsonify({"message": "前端尚未构建，请先在 frontend 目录执行 npm run build"}), 503
        if path:
            target = (dist_dir / path).resolve()
            try:
                target.relative_to(dist_dir)
            except ValueError:
                abort(404)
            if target.is_file():
                return send_from_directory(dist_dir, path)
        return send_from_directory(dist_dir, "index.html")

    @app.errorhandler(ApiError)
    def handle_api_error(error):
        db.session.rollback()
        return jsonify({"message": error.message, "details": error.details}), error.status_code

    @app.errorhandler(IntegrityError)
    def handle_integrity_error(error):
        set_audit_exception(error)
        db.session.rollback()
        app.logger.warning("Database integrity error: %s", error)
        return jsonify({"message": "数据冲突：记录可能已存在或仍被其他数据引用"}), 409

    @app.errorhandler(404)
    def handle_not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"message": "接口不存在"}), 404
        return error

    @app.errorhandler(405)
    def handle_method_not_allowed(error):
        if request.path.startswith("/api/"):
            return jsonify({"message": "请求方法不支持"}), 405
        return error

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        set_audit_exception(error)
        db.session.rollback()
        app.logger.exception("Unhandled error while processing %s %s", request.method, request.path)
        if app.config.get("TESTING"):
            raise error
        return jsonify({"message": "服务器内部错误，请稍后重试或查看后端日志"}), 500

    register_audit_hooks(app)

    from .cli import register_cli

    register_cli(app)

    if app.config.get("AUTO_CREATE_TABLES"):
        from .services.schema import ensure_schema_extensions

        with app.app_context():
            db.create_all()
            ensure_schema_extensions()

    return app