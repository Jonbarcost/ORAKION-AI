import sqlite3

import pytest

from orakion.storage.db import Database, MigrationError, open_database


def test_migrations_apply_and_are_idempotent(tmp_path):
    db = open_database(tmp_path / "a.sqlite3", tmp_path / "bk")
    tables = {r[0] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("users", "sessions", "messages", "model_manifests", "tasks", "task_steps", "audit_events",
              "workspaces", "roles", "schema_migrations"):
        assert t in tables
    assert db.migrate() == []
    assert db.one("SELECT username FROM users WHERE id='usr_local'")["username"] == "local"
    db.close()


def test_altered_migration_is_detected(tmp_path):
    db = open_database(tmp_path / "a.sqlite3")
    db.execute("UPDATE schema_migrations SET checksum='x' WHERE version=1")
    with pytest.raises(MigrationError):
        db.migrate()


def test_foreign_keys_enforced(tmp_path):
    db = open_database(tmp_path / "a.sqlite3")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO messages(id, session_id, role, content, status, created_at)"
                   " VALUES ('m','nope','user','x','complete','t')")


def test_tx_rollback(tmp_path):
    db = open_database(tmp_path / "a.sqlite3")
    with pytest.raises(RuntimeError):
        with db.tx() as c:
            c.execute("INSERT INTO roles(id, name) VALUES ('r1','temp')")
            raise RuntimeError("boom")
    assert db.one("SELECT 1 FROM roles WHERE id='r1'") is None


def test_backup_restorable(tmp_path):
    db = open_database(tmp_path / "a.sqlite3")
    db.execute("INSERT INTO roles(id, name) VALUES ('r2','auditor')")
    dest = db.backup_to(tmp_path / "bk" / "copy.sqlite3")
    restored = Database(dest)
    assert restored.one("SELECT name FROM roles WHERE id='r2'")["name"] == "auditor"
    restored.validate()
