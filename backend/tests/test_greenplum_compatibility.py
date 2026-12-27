from pathlib import Path

from sqlalchemy.dialects.postgresql import psycopg2
from sqlalchemy.schema import CreateIndex, CreateTable

from app.extensions import db


def test_models_are_compatible_with_greenplum_unique_key_rules(app):
    dialect = psycopg2.dialect()
    with app.app_context():
        for table in db.metadata.sorted_tables:
            table_ddl = str(CreateTable(table).compile(dialect=dialect))
            assert "UNIQUE" not in table_ddl.upper(), f"{table.name} contains a database UNIQUE constraint"
            for index in table.indexes:
                assert not index.unique, f"{table.name}.{index.name} is a unique index"
                index_ddl = str(CreateIndex(index).compile(dialect=dialect))
                assert "UNIQUE" not in index_ddl.upper()


def test_greenplum_uses_psycopg2_driver():
    requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    assert "psycopg2-binary" in requirements
    assert "psycopg[binary]" not in requirements

def test_application_level_uniqueness_after_greenplum_schema_adjustment(client):
    server_payload = {
        "name": "GP-UNIQUE-SERVER",
        "ip_address": "10.20.1.20",
        "os_type": "linux",
        "connection_type": "agent",
    }
    first = client.post("/api/servers", json=server_payload)
    assert first.status_code == 201, first.get_json()
    duplicate = client.post("/api/servers", json=server_payload)
    assert duplicate.status_code == 409
    assert "服务器名称已存在" in duplicate.get_json()["message"]

    system_payload = {
        "name": "GP-UNIQUE-SYSTEM",
        "owner": "Tester",
        "environment": "testing",
        "language": "Python",
        "server_id": first.get_json()["server"]["id"],
        "deployment_path": "/opt/greenplum-test",
    }
    assert client.post("/api/systems", json=system_payload).status_code == 201
    duplicate_system = client.post("/api/systems", json=system_payload)
    assert duplicate_system.status_code == 409
    assert "业务系统名称已存在" in duplicate_system.get_json()["message"]

