"""Memória cognitiva permanente (M-0003).

Princípios:
- Tipos cognitivos: contextual, episódica, semântica, procedimental, pessoal e de projeto.
- Toda memória tem escopo (usuário, workspace, sessão), proveniência (origem, referência, evidência), confiança,
  estado de verificação, versão e validade temporal (válida desde / expira em).
- CURADORIA: o que vem da IA (`ai_proposed`) ou de experiência não confirmada entra como PROPOSTA pendente e nunca
  é usado no contexto até o usuário aprovar. Respostas da IA nunca viram fatos automaticamente.
- Ao registrar, a memória é comparada com o que já existe: nova, já conhecida, contradição ou correção.
- Segredos são recusados (detectados pelo Guardian) — memória não é cofre.
- Atualizar/corrigir cria nova versão e marca a anterior como 'superseded' (histórico preservado).
- Esquecer apaga o conteúdo (não apenas oculta) e registra o ato na auditoria.
- Independe do modelo: é texto local no SQLite, recuperado após reinício, exportável.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from orakion.errors import InvalidRequest, NotFound, PolicyDenied
from orakion.guardian.audit import AuditLog
from orakion.guardian.redact import redact_text
from orakion.knowledge.textquery import _fold, fts_or_query, matched_terms, terms
from orakion.storage.db import DEFAULT_WORKSPACE_ID, Database
from orakion.util import new_id, utc_now

SCOPES = ("user", "workspace", "session")
KINDS = ("fact", "preference", "instruction", "note", "problem", "solution", "procedure", "strategy", "result",
         "correction", "experience")
MEMORY_TYPES = ("contextual", "episodica", "semantica", "procedimental", "pessoal", "projeto")
TYPE_LABEL = {"contextual": "contextual", "episodica": "episódica", "semantica": "semântica",
              "procedimental": "procedimental", "pessoal": "pessoal", "projeto": "projeto"}
DEFAULT_TYPE = {"fact": "semantica", "preference": "pessoal", "instruction": "procedimental", "note": "contextual",
                "problem": "episodica", "solution": "procedimental", "procedure": "procedimental",
                "strategy": "procedimental", "result": "episodica", "correction": "semantica",
                "experience": "episodica"}
SOURCES = ("user_explicit", "message", "document", "import", "ai_proposed", "correction", "experience")
UNCONFIRMED_SOURCES = ("ai_proposed", "experience", "message")  # entram pendentes até a curadoria
VERIFICATIONS = ("unverified", "user_confirmed", "verified")
MAX_MEMORY_CHARS = 2000

# limiares da avaliação (heurística lexical; revisáveis)
KNOWN_SIMILARITY = 0.8
RELATED_SIMILARITY = 0.45
CORRECTION_SIMILARITY = 0.15
_CORRECTION = re.compile(r"^\s*(na verdade|corre[cç][aã]o|corrigindo|corrija|retifica|não é mais|agora é|"
                         r"atualiza[cç][aã]o)\b[:,]?\s*", re.I)
_NEG = re.compile(r"\b(não|nunca|jamais|nenhum|nenhuma|sem)\b", re.I)
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass
class RecalledMemory:
    id: str
    kind: str
    scope: str
    content: str
    confidence: float
    reason: str  # "sempre" (preferência/instrução) ou "relevante" (correspondência textual)
    memory_type: str = "semantica"
    verification: str = "user_confirmed"


def _similarity(a: str, b: str) -> float:
    ta, tb = set(terms(a, 64)), set(terms(b, 64))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _conflicts(a: str, b: str) -> bool:
    """Mesmo assunto com valores numéricos diferentes ou polaridade (negação) oposta."""
    na, nb = set(_NUM.findall(a)), set(_NUM.findall(b))
    if na and nb and na != nb:
        return True
    return bool(_NEG.search(_fold(a))) != bool(_NEG.search(_fold(b)))


class MemoryStore:
    def __init__(self, db: Database, audit: AuditLog):
        self.db = db
        self.audit = audit

    # ------------------------------------------------------------------ avaliação
    def assess(self, user_id: str, content: str, *, workspace_id: str = DEFAULT_WORKSPACE_ID,
               session_id: str | None = None) -> dict:
        """Classifica um conteúdo frente à memória: nova | conhecida | contradicao | correcao."""
        body = _CORRECTION.sub("", content or "").strip()
        is_correction = body != (content or "").strip()
        best, best_sim = None, 0.0
        for r in self.search(user_id, body, workspace_id=workspace_id, session_id=session_id, limit=10):
            s = _similarity(body, r["content"])
            if s > best_sim:
                best, best_sim = r, s
        out = {"status": "nova", "similarity": round(best_sim, 2), "match": None, "content": body}
        # pedido explícito de correção aceita assunto relacionado com menos termos em comum
        if best is None or best_sim < (CORRECTION_SIMILARITY if is_correction else RELATED_SIMILARITY):
            return out
        out["match"] = {"id": best["id"], "content": best["content"], "version": best["version"]}
        if is_correction:
            out["status"] = "correcao"
        elif _conflicts(body, best["content"]):
            out["status"] = "contradicao"
        elif best_sim >= KNOWN_SIMILARITY or _fold(body) == _fold(best["content"]):
            out["status"] = "conhecida"
        else:
            out["status"] = "nova"
        return out

    # ------------------------------------------------------------------ escrita
    def remember(self, user_id: str, content: str, *, kind: str = "fact", scope: str = "user",
                 workspace_id: str | None = DEFAULT_WORKSPACE_ID, session_id: str | None = None,
                 source_type: str = "user_explicit", source_ref: str | None = None,
                 confidence: float = 1.0, supersedes: str | None = None, memory_type: str | None = None,
                 project: str | None = None, evidence: str | None = None, verification: str | None = None,
                 expires_at: str | None = None, valid_from: str | None = None, status: str | None = None) -> dict:
        content = (content or "").strip()
        if not content:
            raise InvalidRequest("Memória vazia.")
        if len(content) > MAX_MEMORY_CHARS:
            raise InvalidRequest(f"Memória excede {MAX_MEMORY_CHARS} caracteres.")
        memory_type = memory_type or DEFAULT_TYPE.get(kind, "semantica")
        if kind not in KINDS or scope not in SCOPES or memory_type not in MEMORY_TYPES or source_type not in SOURCES:
            raise InvalidRequest(f"Tipo/escopo/origem inválido (tipos: {MEMORY_TYPES}; classes: {KINDS}; "
                                 f"escopos: {SCOPES}; origens: {SOURCES}).")
        if scope == "session" and not session_id:
            raise InvalidRequest("Escopo 'session' exige session_id.")
        if memory_type == "projeto" and not project:
            raise InvalidRequest("Memória de projeto exige o nome do projeto.")
        if redact_text(content) != content:
            self.audit.record(actor=user_id, action="memory.write", decision="deny",
                              detail={"reason": "segredo detectado"})
            raise PolicyDenied("A memória não armazena segredos (senha, token, chave). Use o cofre de segredos.")
        if not 0.0 <= confidence <= 1.0:
            raise InvalidRequest("Confiança deve estar entre 0 e 1.")
        # curadoria: conteúdo não confirmado pelo usuário nunca nasce ativo
        if source_type in UNCONFIRMED_SOURCES:
            status, verification = "pending", "unverified"
        status = status or "active"
        if status not in ("active", "pending"):
            raise InvalidRequest("Estado inicial deve ser 'active' ou 'pending'.")
        verification = verification or ("user_confirmed" if source_type in ("user_explicit", "correction", "import")
                                         else "unverified")
        if verification not in VERIFICATIONS:
            raise InvalidRequest(f"Verificação inválida ({VERIFICATIONS}).")
        version = 1
        if supersedes:
            prev = self.get(supersedes, user_id)
            version = prev["version"] + 1
        mid = new_id("mem")
        now = utc_now()
        with self.db.tx() as c:
            if supersedes and status == "active":
                c.execute("UPDATE memories SET status='superseded', updated_at=? WHERE id=? AND user_id=?",
                          (now, supersedes, user_id))
            c.execute(
                "INSERT INTO memories(id, user_id, workspace_id, session_id, scope, memory_type, kind, project,"
                " content, source_type, source_ref, evidence, confidence, verification, status, supersedes, version,"
                " valid_from, created_at, updated_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (mid, user_id, workspace_id if scope != "user" else None, session_id if scope == "session" else None,
                 scope, memory_type, kind, project, content, source_type, source_ref, evidence, confidence,
                 verification, status, supersedes, version, valid_from or now, now, now, expires_at))
        self.audit.record(actor=user_id, action="memory.write" if status == "active" else "memory.propose",
                          resource=mid, detail={"kind": kind, "type": memory_type, "scope": scope,
                                                "chars": len(content), "supersedes": supersedes,
                                                "source": source_type})
        return self.get(mid, user_id)

    def teach(self, user_id: str, content: str, **kw) -> dict:
        """Registro explícito pelo usuário com avaliação: evita duplicar, aplica correções e segura contradições.

        Retorna {"assessment": ..., "memory": dict | None, "action": "saved"|"known"|"corrected"|"pending"}.
        """
        a = self.assess(user_id, content, workspace_id=kw.get("workspace_id") or DEFAULT_WORKSPACE_ID,
                        session_id=kw.get("session_id"))
        body = a["content"] or content
        if a["status"] == "conhecida":
            return {"assessment": a, "memory": self.get(a["match"]["id"], user_id), "action": "known"}
        if a["status"] == "correcao":
            kw.setdefault("kind", self.get(a["match"]["id"], user_id)["kind"])
            kw["source_type"] = "correction"
            m = self.remember(user_id, body, supersedes=a["match"]["id"], **kw)
            return {"assessment": a, "memory": m, "action": "corrected"}
        if a["status"] == "contradicao":
            # contradição sem pedido explícito de correção: guarda como proposta para o usuário decidir
            m = self.remember(user_id, body, supersedes=a["match"]["id"], status="pending",
                              evidence=f"contradiz {a['match']['id']}", **kw)
            return {"assessment": a, "memory": m, "action": "pending"}
        return {"assessment": a, "memory": self.remember(user_id, body, **kw), "action": "saved"}

    def propose(self, user_id: str, content: str, *, source_type: str = "ai_proposed", evidence: str | None = None,
                **kw) -> dict:
        """Proposta de aprendizado (da IA ou de uma experiência): fica pendente até aprovação."""
        if source_type not in UNCONFIRMED_SOURCES:
            raise InvalidRequest(f"Propostas vêm de {UNCONFIRMED_SOURCES}.")
        kw.setdefault("confidence", 0.5)
        return self.remember(user_id, content, source_type=source_type, evidence=evidence, **kw)

    def record_experience(self, user_id: str, problem: str, solution: str, *, verified: bool,
                          evidence: str | None = None, project: str | None = None) -> dict:
        """Aprendizado operacional: problema → solução. Só entra ativo se o usuário confirmou que funcionou."""
        text = f"Problema: {problem.strip()}\nSolução: {solution.strip()}"
        mtype = "projeto" if project else "procedimental"
        if verified:
            return self.remember(user_id, text, kind="solution", memory_type=mtype, project=project,
                                 source_type="user_explicit", verification="verified", evidence=evidence)
        return self.propose(user_id, text, source_type="experience", kind="solution", memory_type=mtype,
                            project=project, evidence=evidence)

    def approve(self, memory_id: str, user_id: str, *, verified: bool = False) -> dict:
        m = self.get(memory_id, user_id)
        if m["status"] != "pending":
            raise InvalidRequest("Somente propostas pendentes podem ser aprovadas.")
        now = utc_now()
        with self.db.tx() as c:
            if m["supersedes"]:
                c.execute("UPDATE memories SET status='superseded', updated_at=? WHERE id=? AND user_id=? "
                          "AND status='active'", (now, m["supersedes"], user_id))
            c.execute("UPDATE memories SET status='active', verification=?, confidence=MAX(confidence, 0.9),"
                      " updated_at=?, valid_from=? WHERE id=? AND user_id=?",
                      ("verified" if verified else "user_confirmed", now, now, memory_id, user_id))
        self.audit.record(actor=user_id, action="memory.approve", resource=memory_id, detail={"verified": verified})
        return self.get(memory_id, user_id)

    def reject(self, memory_id: str, user_id: str) -> dict:
        m = self.get(memory_id, user_id)
        if m["status"] != "pending":
            raise InvalidRequest("Somente propostas pendentes podem ser rejeitadas.")
        with self.db.tx() as c:
            c.execute("UPDATE memories SET status='rejected', updated_at=? WHERE id=? AND user_id=?",
                      (utc_now(), memory_id, user_id))
        self.audit.record(actor=user_id, action="memory.reject", resource=memory_id)
        return self.get(memory_id, user_id)

    def mark_outdated(self, memory_id: str, user_id: str) -> dict:
        m = self.get(memory_id, user_id)
        if m["status"] != "active":
            raise InvalidRequest("Somente memórias ativas podem ser marcadas como desatualizadas.")
        now = utc_now()
        with self.db.tx() as c:
            c.execute("UPDATE memories SET status='outdated', expires_at=?, updated_at=? WHERE id=? AND user_id=?",
                      (now, now, memory_id, user_id))
        self.audit.record(actor=user_id, action="memory.outdated", resource=memory_id)
        return self.get(memory_id, user_id)

    def update(self, memory_id: str, user_id: str, content: str) -> dict:
        old = self.get(memory_id, user_id)
        if old["status"] != "active":
            raise InvalidRequest("Somente memórias ativas podem ser atualizadas.")
        return self.remember(user_id, content, kind=old["kind"], scope=old["scope"],
                             workspace_id=old["workspace_id"], session_id=old["session_id"],
                             source_type="correction" if old["source_type"] in UNCONFIRMED_SOURCES
                             else old["source_type"], source_ref=old["source_ref"],
                             confidence=old["confidence"], supersedes=memory_id, memory_type=old["memory_type"],
                             project=old["project"], expires_at=old["expires_at"])

    def forget(self, memory_id: str, user_id: str) -> None:
        """Esquecimento real: conteúdo apagado (inclusive de versões anteriores da mesma cadeia)."""
        self.get(memory_id, user_id)
        chain = [x["id"] for x in self.history(memory_id, user_id)]
        now = utc_now()
        with self.db.tx() as c:
            for mid in chain:
                c.execute("UPDATE memories SET content='', evidence=NULL, status='forgotten', updated_at=? "
                          "WHERE id=? AND user_id=?", (now, mid, user_id))
        self.audit.record(actor=user_id, action="memory.forget", resource=memory_id, detail={"versions": len(chain)})

    # ------------------------------------------------------------------ leitura
    def get(self, memory_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT * FROM memories WHERE id=? AND user_id=?", (memory_id, user_id))
        if not row:
            raise NotFound(f"Memória não encontrada: {memory_id}")
        return dict(row)

    def history(self, memory_id: str, user_id: str) -> list[dict]:
        """Cadeia de versões (da mais nova para a mais antiga)."""
        out = []
        cur: str | None = memory_id
        while cur:
            row = self.db.one("SELECT * FROM memories WHERE id=? AND user_id=?", (cur, user_id))
            if not row:
                break
            out.append(dict(row))
            cur = row["supersedes"]
        return out

    def list(self, user_id: str, *, include_inactive: bool = False, limit: int = 200, status: str | None = None,
             memory_type: str | None = None, project: str | None = None) -> list[dict]:
        sql = "SELECT * FROM memories WHERE user_id=?"
        args: list = [user_id]
        if status:
            sql += " AND status=?"
            args.append(status)
        elif not include_inactive:
            sql += " AND status='active'"
        if memory_type:
            sql += " AND memory_type=?"
            args.append(memory_type)
        if project:
            sql += " AND project=?"
            args.append(project)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        return [dict(r) for r in self.db.query(sql, tuple(args))]

    def pending(self, user_id: str) -> list[dict]:
        return self.list(user_id, status="pending")

    def stats(self, user_id: str) -> dict:
        rows = self.db.query("SELECT status, memory_type, COUNT(*) n FROM memories WHERE user_id=? "
                             "GROUP BY status, memory_type", (user_id,))
        out: dict = {"by_status": {}, "by_type": {}}
        for r in rows:
            out["by_status"][r["status"]] = out["by_status"].get(r["status"], 0) + r["n"]
            if r["status"] == "active":
                out["by_type"][r["memory_type"]] = out["by_type"].get(r["memory_type"], 0) + r["n"]
        return out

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
        """Memórias para o contexto: preferências/instruções visíveis sempre; demais só se relevantes.

        Só memórias ATIVAS e dentro da validade (propostas pendentes, rejeitadas, desatualizadas e expiradas
        nunca entram). Relevância exige ao menos 2 termos significativos em comum (ou 1, se a consulta tiver só 1).
        """
        out: list[RecalledMemory] = []
        used = 0
        always = self.db.query(
            f"SELECT m.* FROM memories m WHERE {self._visible_clause()} AND m.kind IN ('preference','instruction')"
            " ORDER BY m.updated_at DESC LIMIT ?", (user_id, utc_now(), workspace_id, session_id or "", max_items))
        for r in always:
            if used + len(r["content"]) > max_chars:
                break
            out.append(RecalledMemory(r["id"], r["kind"], r["scope"], r["content"], r["confidence"], "sempre",
                                      r["memory_type"], r["verification"]))
            used += len(r["content"])
        ts = terms(query)
        need = 1 if len(ts) <= 1 else 2
        seen = {m.id for m in out}
        for r in self.search(user_id, query, workspace_id=workspace_id, session_id=session_id, limit=max_items * 2):
            if len(out) >= max_items or r["id"] in seen:
                continue
            if matched_terms(ts, r["content"]) < need or used + len(r["content"]) > max_chars:
                continue
            out.append(RecalledMemory(r["id"], r["kind"], r["scope"], r["content"], r["confidence"], "relevante",
                                      r["memory_type"], r["verification"]))
            used += len(r["content"])
        if out:
            now = utc_now()
            with self.db.tx() as c:
                for m in out:
                    c.execute("UPDATE memories SET use_count=use_count+1, last_used_at=? WHERE id=?", (now, m.id))
        return out

    # ------------------------------------------------------------------ exportação
    EXPORT_FIELDS = ("id", "scope", "memory_type", "kind", "project", "content", "source_type", "source_ref",
                     "evidence", "confidence", "verification", "status", "supersedes", "version", "valid_from",
                     "created_at", "updated_at", "expires_at")

    def export(self, user_id: str) -> dict:
        rows = self.db.query("SELECT * FROM memories WHERE user_id=? AND status!='forgotten' ORDER BY created_at",
                             (user_id,))
        data = [{k: r[k] for k in self.EXPORT_FIELDS} for r in rows]
        self.audit.record(actor=user_id, action="memory.export", detail={"count": len(data)})
        return {"format": "orakion-memory/1", "exported_at": utc_now(), "memories": data}

    def import_(self, user_id: str, payload: dict | str) -> dict:
        """Importa memórias ativas de uma exportação (somente escopo de usuário; duplicadas são ignoradas)."""
        if isinstance(payload, str):
            payload = json.loads(payload)
        if payload.get("format") != "orakion-memory/1":
            raise InvalidRequest("Arquivo não é uma exportação de memória ORAKION (orakion-memory/1).")
        added = skipped = 0
        for m in payload.get("memories", []):
            if m.get("status") != "active" or m.get("scope") != "user":
                skipped += 1
                continue
            r = self.teach(user_id, m["content"], kind=m["kind"], memory_type=m["memory_type"],
                           project=m.get("project"), source_type="import", source_ref=f"import:{m['id']}",
                           expires_at=m.get("expires_at"))
            if r["action"] == "saved":
                added += 1
            else:
                skipped += 1
        return {"added": added, "skipped": skipped}
