"""Máquina de estados de tarefas com transições registradas e recuperação após reinício."""

from __future__ import annotations

import json

from orakion.errors import InvalidTransition, NotFound
from orakion.storage.db import Database
from orakion.util import new_id, utc_now

TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}
TRANSITIONS: dict[str, set[str]] = {
    "pending": {"running", "cancelled", "failed", "interrupted"},
    "running": {"awaiting_approval", "succeeded", "failed", "cancelled", "interrupted"},
    "awaiting_approval": {"running", "cancelled", "failed", "interrupted"},
}


class TaskStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, *, user_id: str, session_id: str | None, kind: str, mode: str, budget: dict,
               correlation_id: str | None = None) -> dict:
        tid = new_id("tsk")
        now = utc_now()
        corr = correlation_id or new_id("cor")
        with self.db.tx() as c:
            c.execute("INSERT INTO tasks(id, session_id, user_id, kind, mode, state, correlation_id, budget_json,"
                      " created_at, updated_at) VALUES (?,?,?,?,?,'pending',?,?,?,?)",
                      (tid, session_id, user_id, kind, mode, corr, json.dumps(budget), now, now))
            c.execute("INSERT INTO task_steps(task_id, from_state, to_state, at, detail) VALUES (?,?,?,?,?)",
                      (tid, None, "pending", now, "criada"))
        return self.get(tid)

    def get(self, task_id: str, user_id: str | None = None) -> dict:
        sql = "SELECT * FROM tasks WHERE id = ?"
        params: tuple = (task_id,)
        if user_id is not None:
            sql += " AND user_id = ?"
            params = (task_id, user_id)
        row = self.db.one(sql, params)
        if not row:
            raise NotFound(f"Tarefa não encontrada: {task_id}")
        d = dict(row)
        d["budget"] = json.loads(d.pop("budget_json"))
        d["steps"] = [dict(r) for r in self.db.query(
            "SELECT from_state, to_state, at, detail FROM task_steps WHERE task_id=? ORDER BY id", (task_id,))]
        return d

    def transition(self, task_id: str, to_state: str, detail: str | None = None, *,
                   error_code: str | None = None, error_message: str | None = None) -> None:
        now = utc_now()
        with self.db.tx() as c:
            row = c.execute("SELECT state FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise NotFound(f"Tarefa não encontrada: {task_id}")
            cur = row[0]
            if to_state not in TRANSITIONS.get(cur, set()):
                raise InvalidTransition(f"Transição inválida {cur} -> {to_state}")
            c.execute("UPDATE tasks SET state=?, updated_at=?, error_code=COALESCE(?, error_code),"
                      " error_message=COALESCE(?, error_message) WHERE id=?",
                      (to_state, now, error_code, error_message, task_id))
            c.execute("INSERT INTO task_steps(task_id, from_state, to_state, at, detail) VALUES (?,?,?,?,?)",
                      (task_id, cur, to_state, now, detail))

    def recover_interrupted(self) -> list[str]:
        """Após reinício: tarefas não terminais viram 'interrupted' (não são retomadas às cegas)."""
        ids = [r["id"] for r in self.db.query(
            "SELECT id FROM tasks WHERE state IN ('pending','running','awaiting_approval')")]
        for tid in ids:
            self.transition(tid, "interrupted", "processo reiniciado antes da conclusão")
        return ids
