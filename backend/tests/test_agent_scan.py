import hashlib
import importlib.util
from pathlib import Path

AGENT_PATH = Path(__file__).resolve().parents[2] / "agent" / "systemmonitor_agent.py"
SPEC = importlib.util.spec_from_file_location("systemmonitor_agent", AGENT_PATH)
agent = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(agent)


def test_path_matching_supports_file_globs_and_excluded_directories():
    assert agent.path_matches("app/main.py", ["*.py"])
    assert agent.path_matches("nested/app/tool.dll", ["*.dll"])
    assert not agent.path_matches("app/main.py", ["*.dll"])
    assert agent.path_matches("logs/app.py", ["logs/**"])
    assert agent.path_matches("src/__pycache__/cache.py", ["__pycache__/**"])
    assert agent.path_matches("src/cache", ["cache/**"])
    assert agent.path_matches("backend/.venv/Lib/site.py", [".venv/**"])
    assert agent.path_matches("frontend/node_modules/pkg/index.py", ["node_modules/**"])


def test_scan_directory_collects_filtered_files_and_sha256(tmp_path):
    root = tmp_path / "deployment"
    (root / "src").mkdir(parents=True)
    (root / "logs").mkdir()
    (root / "cache").mkdir()
    (root / "bin").mkdir()
    (root / "src" / "__pycache__").mkdir()
    (root / "docs").mkdir()

    (root / "main.py").write_text("print('main')", encoding="utf-8")
    (root / "src" / "helper.py").write_text("VALUE = 1", encoding="utf-8")
    (root / "bin" / "app.dll").write_bytes(b"binary-dll")
    (root / "docs" / "readme.txt").write_text("ignored", encoding="utf-8")
    (root / "logs" / "debug.py").write_text("ignored log", encoding="utf-8")
    (root / "cache" / "cached.py").write_text("ignored cache", encoding="utf-8")
    (root / "src" / "__pycache__" / "main.cpython.py").write_text("ignored pycache", encoding="utf-8")

    files = agent.scan_directory(
        str(root),
        ["*.py", "*.dll"],
        ["logs/**", "cache/**", "__pycache__/**"],
    )
    paths = [item["relative_path"] for item in files]
    assert paths == ["bin/app.dll", "main.py", "src/helper.py"]
    by_path = {item["relative_path"]: item for item in files}
    assert by_path["main.py"]["sha256"] == hashlib.sha256(b"print('main')").hexdigest()
    assert by_path["bin/app.dll"]["size"] == 10
    assert by_path["main.py"]["modified_at"].endswith("Z")


def test_missing_deployment_path_is_reported_as_failure(tmp_path):
    report = agent.build_scan_report(str(tmp_path / "missing"), ["*.py"], [])
    assert report["status"] == "failed"
    assert report["files"] == []
    assert "不存在或无法访问" in report["error"]

def test_should_scan_reacts_to_config_changes_and_interval():
    now = 1000.0
    assert agent.should_scan(now, 990.0, 30, True, config_changed=False) is False
    assert agent.should_scan(now, 970.0, 30, True, config_changed=False) is True
    assert agent.should_scan(now, 990.0, 30, True, config_changed=True) is True
    assert agent.should_scan(now, None, 300, True, config_changed=False) is True
    assert agent.should_scan(now, 0.0, 30, False, config_changed=True) is False
    # --initial-delay sets last_scan to daemon start time, so no immediate duplicate.
    assert agent.should_scan(now, now, 30, True, config_changed=False) is False


def test_run_scan_target_sends_scope_version(tmp_path):
    (tmp_path / "README.md").write_text("readme", encoding="utf-8")
    captured = {}

    class FakeClient:
        def request_json(self, path, method="GET", payload=None):
            captured["path"] = path
            captured["payload"] = payload
            return {"scan": {"is_baseline": False, "change_count": 0, "file_count": 1}}

    agent.run_scan_target(FakeClient(), {
        "system_id": 12,
        "system_name": "ScopeVersionSystem",
        "deployment_path": str(tmp_path),
        "enabled": True,
        "scope_version": "scope-version-123",
        "rule": {"include": ["*.md"], "exclude": []},
    })
    assert captured["path"] == "/api/agent/scan"
    assert captured["payload"]["scope_version"] == "scope-version-123"
    assert captured["payload"]["system_id"] == 12
