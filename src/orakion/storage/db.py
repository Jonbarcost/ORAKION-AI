"""Acesso ao SQLite local com migrações versionadas, backup prévio e validação."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

from orakion.util import utc_now

LOCAL_USER_ID = "usr_local"
DEFAULT_WORKSPACE_ID = "wsp_default"


class MigrationError(Exception):
    pass


def _migration_files() -> list[tuple[int, str, str]]:
    out = []
    pkg = resources.files("orakion.storage") / "migrations"
    for entry in pkg.iterdir():
        name = entry.name
        if name.endswith(".sql") and name[:4].isdigit():
            out.append((int(name[:4]), name, entry.read_text(encoding="utf-8")))
    return sorted(out)


class Database:
    """Conexão única serializada por lock (uso multi-thread seguro), modo WAL."""

    def __init__(self, path: Path | str, backups_dir: Path | None = None):
        self.path = Path(path) if str(path) != ":memory:" else path
        self.backups_dir = backups_dir
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if str(path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.execute("PRAGMA busy_timeout = 5000")

    # ---- consultas -------------------------------------------------------
    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- migrações -------------------------------------------------------
    def applied_versions(self) -> dict[int, str]:
        self.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        return {r["version"]: r["checksum"] for r in self.query("SELECT version, checksum FROM schema_migrations")}

    def backup_to(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
            finally:
                target.close()
        return dest

    def migrate(self) -> list[str]:
        """Aplica migrações pendentes. Faz backup antes se o banco já possuir dados."""
        applied = self.applied_versions()
        files = _migration_files()
        for version, name, sql in files:
            checksum = hashlib.sha256(sql.encode()).hexdigest()
            if version in applied and applied[version] != checksum:
                raise MigrationError(f"Migração {name} já aplicada com checksum diferente (arquivo alterado).")
        pending = [(v, n, s) for v, n, s in files if v not in applied]
        if not pending:
            return []
        if applied and self.backups_dir and isinstance(self.path, Path):
            stamp = utc_now().replace(":", "").replace("-", "")
            self.backup_to(self.backups_dir / f"pre-migration-{pending[0][0]:04d}-{stamp}.sqlite3")
        done = []
        with self._lock:
            for version, name, sql in pending:
                checksum = hashlib.sha256(sql.encode()).hexdigest()
                try:
                    self._conn.executescript(
                        "BEGIN IMMEDIATE;\n" + sql + "\n"
                        f"INSERT INTO schema_migrations(version, name, checksum, applied_at) "
                        f"VALUES ({version}, '{name}', '{checksum}', '{utc_now()}');\nCOMMIT;"
                    )
                except sqlite3.Error as e:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise MigrationError(f"Falha ao aplicar {name}: {e}") from e
                done.append(name)
        self.validate()
        self._seed()
        return done

    def validate(self) -> None:
        res = self.one("PRAGMA integrity_check")
        if res is None or res[0] != "ok":
            raise MigrationError(f"integrity_check falhou: {res[0] if res else '?'}")
        fk = self.query("PRAGMA foreign_key_check")
        if fk:
            raise MigrationError(f"foreign_key_check encontrou {len(fk)} violações")

    def _seed(self) -> None:
        now = utc_now()
        with self.tx() as c:
            c.execute(
                "INSERT OR IGNORE INTO users(id, username, display_name, created_at) VALUES (?,?,?,?)",
                (LOCAL_USER_ID, "local", "Usuário Local", now),
            )
            c.execute("INSERT OR IGNORE INTO user_roles(user_id, role_id) VALUES (?, 'role_owner')",
                      (LOCAL_USER_ID,))
            c.execute(
                "INSERT OR IGNORE INTO workspaces(id, name, owner_id, created_at) VALUES (?,?,?,?)",
                (DEFAULT_WORKSPACE_ID, "Padrão", LOCAL_USER_ID, now),
            )


def open_database(path: Path | str, backups_dir: Path | None = None) -> Database:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = Database(path, backups_dir)
    db.migrate()
    return db
