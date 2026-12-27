import os

from app import create_app
from app.extensions import db

app = create_app()

if __name__ == "__main__":
    if os.getenv("AUTO_CREATE_TABLES", "true").lower() in ("1", "true", "yes"):
        from app.services.language_rules import ensure_default_language_rules
        from app.services.schema import ensure_schema_extensions

        with app.app_context():
            db.create_all()
            ensure_schema_extensions()
            ensure_default_language_rules()
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    app.run(host=host, port=port, debug=debug, threaded=True)