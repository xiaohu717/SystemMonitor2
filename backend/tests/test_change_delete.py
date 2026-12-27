from datetime import timedelta

from app.extensions import db
from app.models import Alert, ChangeEvent, ChangeSession, Notification, Scan
from app.utils import utcnow
from tests.helpers import create_agent_system, enable_rule, file_item, post_scan


def test_delete_change_session_cleans_events_alerts_and_notifications(client, app):
    ctx = create_agent_system(client, name="DeleteChangeHistorySystem")
    enable_rule(client, ctx["rule_id"], stable_checks=3)
    base_time = utcnow().replace(microsecond=0) - timedelta(minutes=20)
    assert post_scan(client, ctx, [file_item("app.py", "v1")], base_time).status_code == 200

    changed = post_scan(client, ctx, [file_item("app.py", "v2")], base_time + timedelta(minutes=1))
    assert changed.status_code == 200, changed.get_json()
    session_id = changed.get_json()["session"]["id"]

    with app.app_context():
        session = db.session.get(ChangeSession, session_id)
        assert session is not None
        assert ChangeEvent.query.filter_by(session_id=session_id).count() == 1
        alert = Alert.query.filter_by(session_id=session_id).first()
        assert alert is not None
        assert Notification.query.filter_by(alert_id=alert.id).count() == 2

    deleted = client.delete(f"/api/change-sessions/{session_id}")
    assert deleted.status_code == 200, deleted.get_json()
    payload = deleted.get_json()
    assert payload["message"] == "变更历史删除成功"
    assert payload["deleted"]["change_events"] == 1
    assert payload["deleted"]["alerts"] == 1
    assert payload["deleted"]["notifications"] == 2

    with app.app_context():
        assert db.session.get(ChangeSession, session_id) is None
        assert ChangeEvent.query.filter_by(session_id=session_id).count() == 0
        assert Alert.query.filter_by(session_id=session_id).count() == 0
        assert Notification.query.filter_by(system_id=ctx["system_id"]).count() == 0
        # Scan snapshots remain available for future baseline comparisons.
        assert Scan.query.filter_by(system_id=ctx["system_id"]).count() == 2

    assert client.get(f"/api/change-sessions/{session_id}").status_code == 404
    sessions = client.get("/api/change-sessions", query_string={"system_id": ctx["system_id"]}).get_json()
    assert sessions["meta"]["total"] == 0
    assert client.delete(f"/api/change-sessions/{session_id}").status_code == 404
