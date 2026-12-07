"""Sessões e mensagens persistentes. Todas as consultas filtram por usuário (isolamento no dado)."""

from __future__ import annotations

import json

from orakion.errors import InvalidRequest, NotFound
from orakion.storage.db import DEFAULT_WORKSPACE_ID, Database
from orakion.util import new_id, utc_now


class SessionStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, user_id: str, title: str = "Nova Sessão", workspace_id: str = DEFAULT_WORKSPACE_ID) -> dict:
        sid = new_id("ses")
        now = utc_now()
        self.db.execute("INSERT INTO sessions(id, workspace_id, user_id, title, created_at, updated_at)"
                        " VALUES (?,?,?,?,?,?)", (sid, workspace_id, user_id, title[:120] or "Nova Sessão", now, now))
        return self.get(sid, user_id)

    def get(self, session_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT * FROM sessions WHERE id=? AND user_id=?", (session_id, user_id))
        if not row:
            raise NotFound(f"Sessão não encontrada: {session_id}")
        return dict(row)

    def list(self, user_id: str, limit: int = 50, offset: int = 0, workspace_id: str | None = None) -> list[dict]:
        sql = ("SELECT s.*, (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count "
               "FROM sessions s WHERE s.user_id=? AND s.archived=0")
        params: list = [user_id]
        if workspace_id:
            sql += " AND s.workspace_id=?"
            params.append(workspace_id)
        sql += " ORDER BY s.updated_at DESC LIMIT ? OFFSET ?"
        params += [max(1, min(limit, 500)), max(0, offset)]
        return [dict(r) for r in self.db.query(sql, tuple(params))]

    def rename(self, session_id: str, user_id: str, title: str) -> None:
        self.get(session_id, user_id)
        self.db.execute("UPDATE sessions SET title=?, updated_at=? WHERE id=?", (title[:120], utc_now(), session_id))

    def delete(self, session_id: str, user_id: str) -> None:
        self.get(session_id, user_id)
        self.db.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    def touch(self, session_id: str) -> None:
        self.db.execute("UPDATE sessions SET updated_at=? WHERE id=?", (utc_now(), session_id))

    # ------------------------------------------------------------------
    def add_message(self, session_id: str, role: str, content: str, status: str = "complete", *,
                    task_id: str | None = None, model_id: str | None = None, metrics: dict | None = None) -> str:
        mid = new_id("msg")
        self.db.execute(
            "INSERT INTO messages(id, session_id, role, content, status, task_id, model_id, metrics_json, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (mid, session_id, role, content, status, task_id, model_id,
             json.dumps(metrics) if metrics is not None else None, utc_now()),
        )
        return mid

    def messages(self, session_id: str, user_id: str) -> list[dict]:
        self.get(session_id, user_id)
        out = []
        for r in self.db.query("SELECT * FROM messages WHERE session_id=? ORDER BY created_at, rowid", (session_id,)):
            d = dict(r)
            d["metrics"] = json.loads(d.pop("metrics_json")) if d.get("metrics_json") else None
            out.append(d)
        return out

    def get_message(self, message_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT m.* FROM messages m JOIN sessions s ON s.id = m.session_id"
                          " WHERE m.id=? AND s.user_id=?", (message_id, user_id))
        if not row:
            raise NotFound(f"Mensagem não encontrada: {message_id}")
        d = dict(row)
        d["metrics"] = json.loads(d.pop("metrics_json")) if d.get("metrics_json") else None
        return d

    def search(self, user_id: str, query: str, limit: int = 30) -> list[dict]:
        terms = [t for t in query.replace('"', " ").split() if t]
        if not terms:
            raise InvalidRequest("Consulta de busca vazia.")
        fts_q = " ".join(f'"{t}"' for t in terms)
        rows = self.db.query(
            "SELECT m.id, m.session_id, m.role, m.created_at, s.title,"
            " snippet(messages_fts, 0, '[', ']', '…', 12) AS snippet"
            " FROM messages_fts JOIN messages m ON m.rowid = messages_fts.rowid"
            " JOIN sessions s ON s.id = m.session_id"
            " WHERE messages_fts MATCH ? AND s.user_id = ? ORDER BY rank LIMIT ?",
            (fts_q, user_id, limit),
        )
        return [dict(r) for r in rows]

    def export(self, session_id: str, user_id: str, fmt: str = "md") -> str:
        s = self.get(session_id, user_id)
        msgs = self.messages(session_id, user_id)
        if fmt == "json":
            return json.dumps({"session": s, "messages": msgs}, ensure_ascii=False, indent=2)
        if fmt != "md":
            raise InvalidRequest("Formato de exportação suportado: md, json")
        lines = [f"# {s['title']}", "", f"Sessão `{s['id']}` — criada em {s['created_at']} (UTC)", ""]
        names = {"user": "Usuário", "assistant": "ORAKION AI", "system": "Sistema"}
        for m in msgs:
            tag = "" if m["status"] == "complete" else f" _(status: {m['status']})_"
            lines += [f"## {names.get(m['role'], m['role'])}{tag}", "", m["content"], ""]
        return "\n".join(lines)
