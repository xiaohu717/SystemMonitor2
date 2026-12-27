def _create_server(client, name="Lang-Server"):
    response = client.post("/api/servers", json={
        "name": name,
        "ip_address": "10.0.0.20",
        "os_type": "linux",
        "connection_type": "agent",
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()["server"]["id"]


def _create_system(client, server_id, name, language):
    response = client.post("/api/systems", json={
        "name": name,
        "owner": "Tester",
        "environment": "testing",
        "language": language,
        "server_id": server_id,
        "deployment_path": f"/opt/{name.lower()}",
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()["system"]


def test_builtin_language_rules_exist_and_can_be_applied(client):
    rules_response = client.get("/api/language-rules")
    assert rules_response.status_code == 200
    items = rules_response.get_json()["items"]
    by_key = {item["language_key"]: item for item in items}
    assert {"java", "python", "nodejs", "c", "cpp", "csharp"}.issubset(by_key.keys())
    assert all(by_key[key]["builtin"] for key in ("java", "python", "nodejs", "c", "cpp", "csharp"))
    assert "*.py" in by_key["python"]["include_patterns"]
    assert "node_modules/**" in by_key["nodejs"]["exclude_patterns"]
    assert "bin/**" in by_key["csharp"]["exclude_patterns"]

    server_id = _create_server(client)
    java_system = _create_system(client, server_id, "JavaApp", "Java")
    assert "*.jar" in java_system["rule"]["include_patterns"]
    assert "target/**" in java_system["rule"]["exclude_patterns"]

    java_rule = by_key["java"]
    updated = client.put(f"/api/language-rules/{java_rule['id']}", json={
        "name": "Java",
        "description": "自定义 Java 默认规则",
        "include_patterns": ["*.jar", "*.xml"],
        "exclude_patterns": ["target/**", "custom-cache/**"],
        "interval_seconds": 600,
        "stable_checks": 2,
        "session_window_minutes": 45,
        "apply_to_systems": True,
    })
    assert updated.status_code == 200, updated.get_json()
    assert updated.get_json()["applied_systems"] == 1

    refreshed = client.get(f"/api/systems/{java_system['id']}").get_json()["system"]
    assert refreshed["rule"]["include_patterns"] == ["*.jar", "*.xml"]
    assert refreshed["rule"]["exclude_patterns"] == ["target/**", "custom-cache/**"]
    assert refreshed["rule"]["interval_seconds"] == 600
    assert refreshed["rule"]["stable_checks"] == 2
    assert refreshed["rule"]["session_window_minutes"] == 45

    switched = client.put(f"/api/systems/{java_system['id']}", json={"language": "Node.js"})
    assert switched.status_code == 200, switched.get_json()
    switched_rule = switched.get_json()["system"]["rule"]
    assert "*.ts" in switched_rule["include_patterns"]
    assert "node_modules/**" in switched_rule["exclude_patterns"]


def test_custom_language_rule_create_apply_and_delete(client):
    server_id = _create_server(client, name="Custom-Lang-Server")
    created_rule = client.post("/api/language-rules", json={
        "name": "Rust",
        "language_key": "rust",
        "description": "Rust 默认监控规则",
        "include_patterns": ["*.rs", "Cargo.toml"],
        "exclude_patterns": ["target/**"],
        "interval_seconds": 180,
        "stable_checks": 2,
        "session_window_minutes": 20,
        "apply_to_systems": False,
    })
    assert created_rule.status_code == 201, created_rule.get_json()
    rule = created_rule.get_json()["rule"]
    assert rule["builtin"] is False
    assert rule["language_key"] == "rust"

    rust_system = _create_system(client, server_id, "RustApp", "Rust")
    assert rust_system["rule"]["include_patterns"] == ["*.rs", "Cargo.toml"]
    assert rust_system["rule"]["interval_seconds"] == 180

    applied = client.post(f"/api/language-rules/{rule['id']}/apply")
    assert applied.status_code == 200
    assert applied.get_json()["applied_systems"] == 1

    builtin = next(item for item in client.get("/api/language-rules").get_json()["items"] if item["language_key"] == "java")
    blocked = client.delete(f"/api/language-rules/{builtin['id']}")
    assert blocked.status_code == 409
    assert "不能删除" in blocked.get_json()["message"]

    deleted = client.delete(f"/api/language-rules/{rule['id']}")
    assert deleted.status_code == 200