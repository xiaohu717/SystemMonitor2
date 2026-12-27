from datetime import timedelta

from app.extensions import db
from app.models import (
    Alert,
    ApprovedChange,
    ChangeEvent,
    ChangeSession,
    MonitorRule,
    MonitoredSystem,
    Notification,
    Scan,
    ScanFile,
)
from app.utils import iso, utcnow
from tests.helpers import create_agent_system, enable_rule, file_item, post_scan


def test_delete_system_bulk_cleans_related_history(client, app):
    ctx = create_agent_system(client, name="DeleteHistorySystem")
    enable_rule(client, ctx["rule_id"], stable_checks=3)
    base_time = utcnow().replace(microsecond=0) - timedelta(minutes=10)

    assert post_scan(client, ctx, [file_item("app.py", "v1")], base_time).status_code == 200
    changed_time = base_time + timedelta(minutes=1)
    changed = post_scan(client, ctx, [file_item("app.py", "v2")], changed_time)
    assert changed.status_code == 200, changed.get_json()

    approval = client.post("/api/approvals", json={
        "system_id": ctx["system_id"],
        "title": "删除测试批准记录",
        "ticket_no": "CHG-DELETE-001",
        "approved_by": "Tester",
        "expected_changes": [{"path": "other.py", "change_type": "modified"}],
        "starts_at": iso(base_time),
    })
    assert approval.status_code == 201, approval.get_json()

    with app.app_context():
        system_id = ctx["system_id"]
        assert Scan.query.filter_by(system_id=system_id).count() == 2
        assert ScanFile.query.filter(ScanFile.scan_id.in_(
            db.session.query(Scan.id).filter(Scan.system_id == system_id)
        )).count() > 0
        assert ChangeSession.query.filter_by(system_id=system_id).count() == 1
        assert ChangeEvent.query.filter_by(system_id=system_id).count() == 1
        assert ApprovedChange.query.filter_by(system_id=system_id).count() == 1
        assert Alert.query.filter_by(system_id=system_id).count() >= 1
        assert Notification.query.filter_by(system_id=system_id).count() >= 1

    deleted = client.delete(f"/api/systems/{ctx['system_id']}")
    assert deleted.status_code == 200, deleted.get_json()

    with app.app_context():
        system_id = ctx["system_id"]
        assert db.session.get(MonitoredSystem, system_id) is None
        assert MonitorRule.query.filter_by(system_id=system_id).count() == 0
        assert Scan.query.filter_by(system_id=system_id).count() == 0
        assert ChangeSession.query.filter_by(system_id=system_id).count() == 0
        assert ChangeEvent.query.filter_by(system_id=system_id).count() == 0
        assert ApprovedChange.query.filter_by(system_id=system_id).count() == 0
        assert Alert.query.filter_by(system_id=system_id).count() == 0
        assert Notification.query.filter_by(system_id=system_id).count() == 0
