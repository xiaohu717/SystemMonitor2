import fnmatch
import hashlib
import posixpath
import re
import uuid

from sqlalchemy import func

from ..constants import DEFAULT_EXCLUDE_PATTERNS, DEFAULT_INCLUDE_PATTERNS
from ..extensions import db
from ..models import (
    Alert,
    ApprovedChange,
    ChangeEvent,
    ChangeSession,
    MonitorRule,
    Scan,
    ScanFile,
)
from ..utils import ensure_utc, parse_datetime, utcnow
from .notifications import notify_alert

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def normalize_rule_pattern(pattern):
    text = str(pattern or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def path_matches_rule(relative_path, patterns):
    rel = str(relative_path or "").replace("\\", "/").strip("/")
    rel_folded = rel.casefold()
    name_folded = rel.rsplit("/", 1)[-1].casefold()
    for raw in patterns or []:
        pattern = normalize_rule_pattern(raw).casefold()
        if not pattern:
            continue
        prefix = pattern[:-3].rstrip("/") if pattern.endswith("/**") else None
        if fnmatch.fnmatch(rel_folded, pattern):
            return True
        if "/" not in pattern and fnmatch.fnmatch(name_folded, pattern):
            return True
        if pattern.endswith("/"):
            folder = pattern.rstrip("/")
            if rel_folded == folder or rel_folded.startswith(folder + "/"):
                return True
        if prefix is not None:
            if rel_folded == prefix or rel_folded.startswith(prefix + "/"):
                return True
            if "/" not in prefix and prefix in rel_folded.split("/"):
                return True
            if prefix.startswith("**/") and ("/" + prefix[3:]) in ("/" + rel_folded):
                return True
    return False


def path_is_in_rule_scope(relative_path, rule):
    includes = rule.include_patterns or []
    excludes = rule.exclude_patterns or []
    return bool(includes) and path_matches_rule(relative_path, includes) and not path_matches_rule(relative_path, excludes)


def normalize_relative_path(value, field_name="文件路径"):
    if value is None or str(value).strip() == "":
        raise ValueError(f"{field_name}不能为空")
    path = str(value).strip().replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise ValueError(f"{field_name}必须为相对部署目录的路径")
    normalized = posixpath.normpath(path)
    if normalized in (".", "..") or normalized.startswith("../"):
        raise ValueError(f"{field_name}不能包含上级目录跳转")
    return normalized


def normalize_scan_files(raw_files):
    if not isinstance(raw_files, list):
        raise ValueError("files 必须为数组")
    normalized = {}
    for index, item in enumerate(raw_files):
        if not isinstance(item, dict):
            raise ValueError(f"第 {index + 1} 个文件信息格式不正确")
        relative_path = normalize_relative_path(item.get("relative_path"), f"第 {index + 1} 个文件路径")
        if relative_path in normalized:
            raise ValueError(f"文件路径重复：{relative_path}")
        sha = str(item.get("sha256") or "").strip().lower()
        if not SHA256_RE.match(sha):
            raise ValueError(f"文件 {relative_path} 的 SHA256 格式不正确")
        try:
            size = int(item.get("size", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"文件 {relative_path} 的大小格式不正确") from exc
        if size < 0:
            raise ValueError(f"文件 {relative_path} 的大小不能为负数")
        modified_at = parse_datetime(item.get("modified_at"), f"文件 {relative_path} 的修改时间")
        raw_name = str(item.get("name") or "").strip()
        name = raw_name or posixpath.basename(relative_path)
        normalized[relative_path] = {
            "relative_path": relative_path,
            "name": name[:500],
            "size": size,
            "modified_at": modified_at,
            "sha256": sha,
        }
    return normalized


def calculate_fingerprint(files_map):
    digest = hashlib.sha256()
    for relative_path in sorted(files_map):
        digest.update(relative_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files_map[relative_path]["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _ensure_rule(system):
    if system.rule:
        return system.rule
    rule = MonitorRule(
        system=system,
        include_patterns=list(DEFAULT_INCLUDE_PATTERNS),
        exclude_patterns=list(DEFAULT_EXCLUDE_PATTERNS),
    )
    db.session.add(rule)
    db.session.flush()
    return rule


def _window_seconds(now, earlier):
    return (ensure_utc(now) - ensure_utc(earlier)).total_seconds()


def evaluate_event_authorization(system, change, detected_at):
    approvals = (
        ApprovedChange.query.filter(
            ApprovedChange.system_id == system.id,
            ApprovedChange.status == "active",
            ApprovedChange.starts_at <= detected_at,
            db.or_(ApprovedChange.expires_at.is_(None), ApprovedChange.expires_at >= detected_at),
        )
        .order_by(ApprovedChange.starts_at.desc(), ApprovedChange.id.desc())
        .all()
    )
    pending_match = None
    for approval in approvals:
        approved_path = (approval.deployment_path or "").strip()
        if approved_path and approved_path != system.deployment_path:
            continue
        expected_changes = approval.expected_changes or []
        if not expected_changes:
            if approved_path:
                return (
                    "authorized",
                    f"匹配批准记录 {approval.approval_code}（工单 {approval.ticket_no}）及业务系统检测路径",
                    approval.id,
                )
            continue
        for expected in expected_changes:
            if not isinstance(expected, dict):
                continue
            try:
                expected_path = normalize_relative_path(expected.get("path"), "批准记录的路径")
            except ValueError:
                continue
            if expected_path != change["relative_path"]:
                continue
            expected_type = expected.get("change_type")
            if expected_type and expected_type != change["change_type"]:
                continue
            if "before_sha256" in expected:
                expected_before = (expected.get("before_sha256") or "").lower() or None
                if expected_before != change.get("before_sha256"):
                    continue
            if "after_sha256" in expected:
                expected_after = (expected.get("after_sha256") or "").lower() or None
                if expected_after != change.get("after_sha256"):
                    continue
                return (
                    "authorized",
                    f"匹配批准记录 {approval.approval_code}（工单 {approval.ticket_no}）及目标文件 Hash",
                    approval.id,
                )
            if change["change_type"] == "deleted":
                return (
                    "authorized",
                    f"匹配批准记录 {approval.approval_code}（工单 {approval.ticket_no}）的删除变更",
                    approval.id,
                )
            pending_match = (
                approval,
                f"批准记录 {approval.approval_code} 已匹配路径，但缺少目标文件 Hash，需人工确认",
            )
    if pending_match:
        approval, note = pending_match
        return "pending", note, approval.id
    return "unauthorized", "未找到与当前路径、变更类型及文件 Hash 匹配的有效批准记录", None


def _resolve_silent_alerts(session, types, note):
    alerts = Alert.query.filter(
        Alert.session_id == session.id,
        Alert.status != "resolved",
        Alert.alert_type.in_(types),
    ).all()
    clock = utcnow()
    for alert in alerts:
        alert.status = "resolved"
        alert.resolved_at = clock
        alert.handle_note = note
        if not alert.acknowledged_at:
            alert.acknowledged_at = clock
    return alerts


def _sync_session_alert(session, scan=None):
    system = session.system
    session_code = session.session_code
    if session.authorization_status == "authorized":
        _resolve_silent_alerts(session, ["unauthorized_change", "pending_confirmation"], "变更已匹配有效批准记录")
        return None

    if session.authorization_status == "unauthorized":
        _resolve_silent_alerts(session, ["pending_confirmation"], "已升级为疑似未经授权变更")
        alert = Alert.query.filter_by(session_id=session.id, alert_type="unauthorized_change").order_by(Alert.id.desc()).first()
        message = (
            f"变更会话 {session_code} 共涉及 {session.change_count} 个文件"
            f"（新增 {session.added_count}、修改 {session.modified_count}、删除 {session.deleted_count}），"
            "未找到匹配的有效批准记录，请立即核查部署来源。"
        )
        if alert is None:
            alert = Alert(
                alert_code=f"TMP-{uuid.uuid4().hex}",
                system_id=system.id,
                session_id=session.id,
                scan_id=scan.id if scan else None,
                alert_type="unauthorized_change",
                severity="high",
                status="open",
                title=f"疑似未经授权变更 - {system.name}",
                message=message,
            )
            db.session.add(alert)
            db.session.flush()
            alert.alert_code = f"ALT{alert.id:05d}"
            db.session.flush()
            notify_alert(alert)
        else:
            was_resolved = alert.status == "resolved"
            alert.message = message
            alert.scan_id = scan.id if scan else alert.scan_id
            if was_resolved:
                alert.status = "open"
                alert.resolved_at = None
                alert.acknowledged_at = None
                alert.handled_by = None
                alert.handle_note = None
                alert.severity = "high"
                notify_alert(alert)
        return alert

    _resolve_silent_alerts(session, ["unauthorized_change"], "存在待确认批准记录")
    alert = Alert.query.filter_by(session_id=session.id, alert_type="pending_confirmation").order_by(Alert.id.desc()).first()
    message = (
        f"变更会话 {session_code} 涉及 {session.change_count} 个文件，已匹配批准记录，"
        "但批准记录缺少目标文件 Hash 或完整证据，请人工确认。"
    )
    if alert is None:
        alert = Alert(
            alert_code=f"TMP-{uuid.uuid4().hex}",
            system_id=system.id,
            session_id=session.id,
            scan_id=scan.id if scan else None,
            alert_type="pending_confirmation",
            severity="medium",
            status="open",
            title=f"变更待确认 - {system.name}",
            message=message,
        )
        db.session.add(alert)
        db.session.flush()
        alert.alert_code = f"ALT{alert.id:05d}"
        db.session.flush()
        notify_alert(alert)
    else:
        alert.message = message
    return alert


def _recalculate_session_counts(session):
    session.change_count = (
        db.session.query(func.count(func.distinct(ChangeEvent.relative_path)))
        .filter(ChangeEvent.session_id == session.id)
        .scalar()
        or 0
    )
    db.session.flush()


def _session_authorization_status(session):
    statuses = [event.authorization_status for event in session.events]
    if any(item == "unauthorized" for item in statuses):
        return "unauthorized"
    if any(item == "pending" for item in statuses):
        return "pending"
    return "authorized"


def ingest_success_report(system, payload, now=None, trigger_type="agent"):
    normalized = normalize_scan_files(payload.get("files", []))
    clock = parse_datetime(payload.get("completed_at"), "检测完成时间") or now or utcnow()
    started_at = parse_datetime(payload.get("started_at"), "检测开始时间")
    rule = _ensure_rule(system)

    previous_scan = (
        Scan.query.filter_by(system_id=system.id, status="success")
        .order_by(Scan.completed_at.desc(), Scan.id.desc())
        .first()
    )
    previous_files = {}
    if previous_scan:
        previous_files = {item.relative_path: item for item in previous_scan.files}

    reported_scope_version = str(payload.get("scope_version") or "").strip() or None
    scope_changed = False
    if (
        previous_scan
        and reported_scope_version
        and rule.scope_version
        and reported_scope_version == rule.scope_version
    ):
        if previous_scan.scope_version:
            scope_changed = previous_scan.scope_version != reported_scope_version
        elif rule.scope_changed_at and previous_scan.completed_at:
            scope_changed = ensure_utc(previous_scan.completed_at) < ensure_utc(rule.scope_changed_at)

    fingerprint = calculate_fingerprint(normalized)
    total_size = sum(item["size"] for item in normalized.values())
    scan = Scan(
        system_id=system.id,
        status="success",
        trigger_type=trigger_type,
        started_at=started_at,
        completed_at=clock,
        duration_ms=int((ensure_utc(clock) - ensure_utc(started_at)).total_seconds() * 1000) if started_at else None,
        fingerprint=fingerprint,
        file_count=len(normalized),
        total_size=total_size,
        is_baseline=previous_scan is None,
        agent_version=str(payload.get("agent_version") or system.agent_version or "")[:40] or None,
        scope_version=reported_scope_version,
    )
    db.session.add(scan)
    db.session.flush()

    changes = []
    for relative_path, info in normalized.items():
        previous = previous_files.get(relative_path)
        if previous is None:
            # Files newly entering the monitoring scope after a rule change are
            # baseline entries, not newly created deployment files.
            change_type = "unchanged" if (previous_scan is None or scope_changed) else "added"
            if change_type == "added":
                changes.append({
                    "relative_path": relative_path,
                    "file_name": info["name"],
                    "change_type": "added",
                    "before_size": None,
                    "after_size": info["size"],
                    "before_modified_at": None,
                    "after_modified_at": info["modified_at"],
                    "before_sha256": None,
                    "after_sha256": info["sha256"],
                })
        elif previous.sha256 != info["sha256"]:
            change_type = "modified"
            changes.append({
                "relative_path": relative_path,
                "file_name": info["name"],
                "change_type": "modified",
                "before_size": previous.size,
                "after_size": info["size"],
                "before_modified_at": previous.modified_at,
                "after_modified_at": info["modified_at"],
                "before_sha256": previous.sha256,
                "after_sha256": info["sha256"],
            })
        else:
            change_type = "unchanged"
        db.session.add(
            ScanFile(
                scan_id=scan.id,
                name=info["name"],
                relative_path=relative_path,
                size=info["size"],
                modified_at=info["modified_at"],
                sha256=info["sha256"],
                change_type=change_type,
                collected_at=clock,
            )
        )

    if previous_scan:
        for relative_path, previous in previous_files.items():
            if relative_path not in normalized and path_is_in_rule_scope(relative_path, rule):
                changes.append({
                    "relative_path": relative_path,
                    "file_name": previous.name,
                    "change_type": "deleted",
                    "before_size": previous.size,
                    "after_size": None,
                    "before_modified_at": previous.modified_at,
                    "after_modified_at": None,
                    "before_sha256": previous.sha256,
                    "after_sha256": None,
                })

    scan.added_count = sum(1 for item in changes if item["change_type"] == "added")
    scan.modified_count = sum(1 for item in changes if item["change_type"] == "modified")
    scan.deleted_count = sum(1 for item in changes if item["change_type"] == "deleted")

    session = None
    if changes:
        open_session = (
            ChangeSession.query.filter(
                ChangeSession.system_id == system.id,
                ChangeSession.status.in_(["active", "stabilizing"]),
            )
            .order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc())
            .first()
        )
        window = max(1, rule.session_window_minutes) * 60
        if open_session and _window_seconds(clock, open_session.last_change_at) > window:
            open_session.status = "stable"
            open_session.stabilized_at = clock
            open_session = None
        if open_session is None:
            open_session = ChangeSession(
                session_code=f"TMP-{uuid.uuid4().hex}",
                system_id=system.id,
                status="active",
                authorization_status="pending",
                started_at=clock,
                last_change_at=clock,
            )
            db.session.add(open_session)
            db.session.flush()
            open_session.session_code = f"CHG{open_session.id:04d}"
            db.session.flush()
        else:
            open_session.status = "active"
            open_session.stabilized_at = None
        open_session.last_change_at = clock
        open_session.stable_run_count = 0
        open_session.scan_count += 1
        session = open_session

        for change in changes:
            auth_status, auth_note, approval_id = evaluate_event_authorization(system, change, clock)
            event = ChangeEvent(
                session_id=session.id,
                scan_id=scan.id,
                system_id=system.id,
                relative_path=change["relative_path"],
                file_name=change["file_name"],
                change_type=change["change_type"],
                before_size=change["before_size"],
                after_size=change["after_size"],
                before_modified_at=change["before_modified_at"],
                after_modified_at=change["after_modified_at"],
                before_sha256=change["before_sha256"],
                after_sha256=change["after_sha256"],
                authorization_status=auth_status,
                authorization_note=auth_note,
                approved_change_id=approval_id,
                detected_at=clock,
            )
            db.session.add(event)
        session.added_count += scan.added_count
        session.modified_count += scan.modified_count
        session.deleted_count += scan.deleted_count
        db.session.flush()
        _recalculate_session_counts(session)
        db.session.refresh(session)
        session.authorization_status = _session_authorization_status(session)
        _sync_session_alert(session, scan=scan)
    else:
        open_session = (
            ChangeSession.query.filter(
                ChangeSession.system_id == system.id,
                ChangeSession.status.in_(["active", "stabilizing"]),
            )
            .order_by(ChangeSession.last_change_at.desc(), ChangeSession.id.desc())
            .first()
        )
        if open_session:
            open_session.stable_run_count += 1
            open_session.status = "stabilizing"
            if open_session.stable_run_count >= max(1, rule.stable_checks):
                open_session.status = "stable"
                open_session.stabilized_at = clock
            session = open_session

    system.latest_fingerprint = fingerprint
    system.last_scan_at = clock
    system.last_success_at = clock
    if system.path_valid is False:
        system.path_valid = True
        system.path_checked_at = clock
        system.path_validation_message = "检测代理已完成目录扫描，部署路径有效"
    rule.last_run_at = clock
    db.session.flush()
    return scan, session, changes


def record_failed_scan(system, payload, now=None):
    clock = parse_datetime(payload.get("completed_at"), "检测完成时间") or now or utcnow()
    started_at = parse_datetime(payload.get("started_at"), "检测开始时间")
    error = str(payload.get("error") or "检测代理未提供错误信息")[:2000]
    scan = Scan(
        system_id=system.id,
        status="failed",
        trigger_type="agent",
        started_at=started_at,
        completed_at=clock,
        duration_ms=int((ensure_utc(clock) - ensure_utc(started_at)).total_seconds() * 1000) if started_at else None,
        fingerprint=None,
        file_count=0,
        total_size=0,
        agent_version=str(payload.get("agent_version") or system.agent_version or "")[:40] or None,
        error_message=error,
    )
    db.session.add(scan)
    db.session.flush()
    system.last_scan_at = clock
    if system.rule:
        system.rule.last_run_at = clock
    if "路径" in error or "path" in error.lower() or "directory" in error.lower() or "不存在" in error:
        system.path_valid = False
        system.path_checked_at = clock
        system.path_validation_message = error

    alert = Alert.query.filter_by(system_id=system.id, alert_type="detection_failed", status="open").order_by(Alert.id.desc()).first()
    message = f"检测程序无法完成部署目录扫描，历史基线未被修改，不会误判文件删除。错误信息：{error}"
    if alert is None:
        alert = Alert(
            alert_code=f"TMP-{uuid.uuid4().hex}",
            system_id=system.id,
            scan_id=scan.id,
            alert_type="detection_failed",
            severity="high",
            status="open",
            title=f"检测失败 - {system.name}",
            message=message,
        )
        db.session.add(alert)
        db.session.flush()
        alert.alert_code = f"ALT{alert.id:05d}"
        db.session.flush()
        notify_alert(alert)
    else:
        alert.scan_id = scan.id
        alert.message = message
    db.session.flush()
    return scan, alert


def reassess_session(session):
    db.session.flush()
    db.session.refresh(session)
    if not session.events:
        return session
    for event in session.events:
        change = {
            "relative_path": event.relative_path,
            "change_type": event.change_type,
            "before_sha256": event.before_sha256,
            "after_sha256": event.after_sha256,
        }
        auth_status, auth_note, approval_id = evaluate_event_authorization(session.system, change, event.detected_at)
        event.authorization_status = auth_status
        event.authorization_note = auth_note
        event.approved_change_id = approval_id
    db.session.flush()
    db.session.refresh(session)
    session.authorization_status = _session_authorization_status(session)
    _sync_session_alert(session)
    db.session.flush()
    return session


def reassess_system_events(system, starts_at, expires_at=None):
    query = ChangeEvent.query.filter(
        ChangeEvent.system_id == system.id,
        ChangeEvent.detected_at >= starts_at,
    )
    if expires_at:
        query = query.filter(ChangeEvent.detected_at <= expires_at)
    session_ids = [row[0] for row in query.with_entities(ChangeEvent.session_id).distinct().all()]
    updated_sessions = []
    for session_id in session_ids:
        session = db.session.get(ChangeSession, session_id)
        if session:
            reassess_session(session)
            updated_sessions.append(session)
    return updated_sessions