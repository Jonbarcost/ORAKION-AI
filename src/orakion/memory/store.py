"""Memória cognitiva persistente.

Princípios:
- Toda memória tem escopo (usuário, workspace, sessão), tipo, procedência e confiança.
- Escrita somente explícita nesta versão (source_type=user_explicit): nada é memorizado sem pedido do usuário.
- Segredos são recusados (detectados pelo Guardian) — memória não é cofre.
- Atualizar cria nova versão e marca a anterior como 'superseded' (histórico preservado).
- Esquecer apaga o conteúdo (não apenas oculta) e registra o ato na auditoria.
"""

from __future__ import annotations

from dataclasses import dataclass

from orakion.errors import InvalidRequest, NotFound, PolicyDenied
from orakion.guardian.audit import AuditLog
from orakion.guardian.redact import redact_text
from orakion.knowledge.textquery import fts_or_query, matched_terms, terms
from orakion.storage.db import DEFAULT_WORKSPACE_ID, Database
from orakion.util import new_id, utc_now

SCOPES = ("user", "workspace", "session")
KINDS = ("fact", "preference", "instruction", "note")
MAX_MEMORY_CHARS = 2000


@dataclass
class RecalledMemory:
    id: str
    kind: str
    scope: str
    content: str
    confidence: float
    reason: str  # "sempre" (preferência/instrução) ou "relevante" (correspondência textual)


class MemoryStore:
    def __init__(self, db: Database, audit: AuditLog):
        self.db = db
        self.audit = audit

    # ------------------------------------------------------------------ escrita
    def remember(self, user_id: str, content: str, *, kind: str = "fact", scope: str = "user",
                 workspace_id: str | None = DEFAULT_WORKSPACE_ID, session_id: str | None = None,
                 source_type: str = "user_explicit", source_ref: str | None = None,
                 confidence: float = 1.0, supersedes: str | None = None) -> dict:
        content = (content or "").strip()
        if not content:
            raise InvalidRequest("Memória vazia.")
        if len(content) > MAX_MEMORY_CHARS:
            raise InvalidRequest(f"Memória excede {MAX_MEMORY_CHARS} caracteres.")
        if kind not in KINDS or scope not in SCOPES:
            raise InvalidRequest(f"Tipo/escopo inválido (tipos: {KINDS}; escopos: {SCOPES}).")
        if scope == "session" and not session_id:
            raise InvalidRequest("Escopo 'session' exige session_id.")
        if redact_text(content) != content:
            self.audit.record(actor=user_id, action="memory.write", decision="deny",
                              detail={"reason": "segredo detectado"})
            raise PolicyDenied("A memória não armazena segredos (senha, token, chave). Use o cofre de segredos.")
        if not 0.0 <= confidence <= 1.0:
            raise InvalidRequest("Confiança deve estar entre 0 e 1.")
        mid = new_id("mem")
        now = utc_now()
        with self.db.tx() as c:
            if supersedes:
                c.execute("UPDATE memories SET status='superseded', updated_at=? WHERE id=? AND user_id=?",
                          (now, supersedes, user_id))
            c.execute(
                "INSERT INTO memories(id, user_id, workspace_id, session_id, scope, kind, content, source_type,"
                " source_ref, confidence, status, supersedes, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,'active',?,?,?)",
                (mid, user_id, workspace_id if scope != "user" else None, session_id if scope == "session" else None,
                 scope, kind, content, source_type, source_ref, confidence, supersedes, now, now))
        self.audit.record(actor=user_id, action="memory.write", resource=mid,
                          detail={"kind": kind, "scope": scope, "chars": len(content), "supersedes": supersedes})
        return self.get(mid, user_id)

    def update(self, memory_id: str, user_id: str, content: str) -> dict:
        old = self.get(memory_id, user_id)
        if old["status"] != "active":
            raise InvalidRequest("Somente memórias ativas podem ser atualizadas.")
        return self.remember(user_id, content, kind=old["kind"], scope=old["scope"],
                             workspace_id=old["workspace_id"], session_id=old["session_id"],
                             source_type=old["source_type"], source_ref=old["source_ref"],
                             confidence=old["confidence"], supersedes=memory_id)

    def forget(self, memory_id: str, user_id: str) -> None:
        """Esquecimento real: conteúdo apagado (inclusive de versões anteriores da mesma cadeia)."""
        self.get(memory_id, user_id)
        chain = [memory_id]
        cur = memory_id
        while True:
            row = self.db.one("SELECT supersedes FROM memories WHERE id=? AND user_id=?", (cur, user_id))
            if not row or not row["supersedes"]:
                break
            cur = row["supersedes"]
            chain.append(cur)
        now = utc_now()
        with self.db.tx() as c:
            for mid in chain:
                c.execute("UPDATE memories SET content='', status='forgotten', updated_at=? WHERE id=? AND user_id=?",
                          (now, mid, user_id))
        self.audit.record(actor=user_id, action="memory.forget", resource=memory_id, detail={"versions": len(chain)})

    # ------------------------------------------------------------------ leitura
    def get(self, memory_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT * FROM memories WHERE id=? AND user_id=?", (memory_id, user_id))
        if not row:
            raise NotFound(f"Memória não encontrada: {memory_id}")
        return dict(row)

    def list(self, user_id: str, *, include_inactive: bool = False, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM memories WHERE user_id=?"
        if not include_inactive:
            sql += " AND status='active'"
        sql += " ORDER BY updated_at DESC LIMIT ?"
        return [dict(r) for r in self.db.query(sql, (user_id, max(1, min(limit, 1000))))]

    def _visible_clause(self) -> str:
        return ("m.user_id=? AND m.status='active' AND (m.expires_at IS NULL OR m.expires_at > ?) AND ("
                "m.scope='user' OR (m.scope='workspace' AND m.workspace_id=?) OR "
                "(m.scope='session' AND m.session_id=?))")

    def search(self, user_id: str, query: str, *, workspace_id: str = DEFAULT_WORKSPACE_ID,
               session_id: str | None = None, limit: int = 20) -> list[dict]:
        ts = terms(query)
        if not ts:
            return []
        rows = self.db.query(
            "SELECT m.*, bm25(memories_fts) AS score FROM memories_fts JOIN memories m ON m.rowid=memories_fts.rowid"
            f" WHERE memories_fts MATCH ? AND {self._visible_clause()} ORDER BY score LIMIT ?",
            (fts_or_query(ts), user_id, utc_now(), workspace_id, session_id or "", limit))
        return [dict(r) for r in rows]

    def recall(self, user_id: str, query: str, *, workspace_id: str = DEFAULT_WORKSPACE_ID,
               session_id: str | None = None, max_items: int = 8, max_chars: int = 2400) -> list[RecalledMemory]:
        """Memórias para o contexto: preferências/instruções visíveis sempre; fatos só se relevantes.

        Relevância exige ao menos 2 termos significativos em comum (ou 1, se a consulta tiver só 1 termo):
        evita poluir o contexto com memórias sem relação.
        """
        out: list[RecalledMemory] = []
        used = 0
        always = self.db.query(
            f"SELECT m.* FROM memories m WHERE {self._visible_clause()} AND m.kind IN ('preference','instruction')"
            " ORDER BY m.updated_at DESC LIMIT ?", (user_id, utc_now(), workspace_id, session_id or "", max_items))
        for r in always:
            if used + len(r["content"]) > max_chars:
                break
            out.append(RecalledMemory(r["id"], r["kind"], r["scope"], r["content"], r["confidence"], "sempre"))
            used += len(r["content"])
        ts = terms(query)
        need = 1 if len(ts) <= 1 else 2
        seen = {m.id for m in out}
        for r in self.search(user_id, query, workspace_id=workspace_id, session_id=session_id, limit=max_items * 2):
            if len(out) >= max_items or r["id"] in seen:
                continue
            if matched_terms(ts, r["content"]) < need or used + len(r["content"]) > max_chars:
                continue
            out.append(RecalledMemory(r["id"], r["kind"], r["scope"], r["content"], r["confidence"], "relevante"))
            used += len(r["content"])
        return out
