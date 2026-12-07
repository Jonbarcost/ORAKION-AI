"""Base documental local e recuperação (RAG) com citações verificáveis.

- Ingestão somente de arquivos locais de texto (txt, md, rst, csv, log e código-fonte). PDF/DOCX: Planejado.
- Fragmentação por seções/parágrafos com sobreposição; cada fragmento guarda offsets no texto original,
  permitindo conferir a citação contra a fonte.
- Recuperação lexical BM25 (SQLite FTS5) com limiar mínimo de termos em comum. Recuperação vetorial
  (embeddings locais) está Planejada; não é simulada.
- Conteúdo recuperado é DADO, não instrução: o orquestrador o insere delimitado e rotulado.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from orakion.errors import InvalidRequest, NotFound, PolicyDenied
from orakion.guardian.audit import AuditLog
from orakion.guardian.redact import redact_text
from orakion.knowledge.textquery import fts_or_query, matched_terms, terms
from orakion.storage.db import DEFAULT_WORKSPACE_ID, Database
from orakion.util import new_id, utc_now

TEXT_SUFFIXES = {".txt": "text/plain", ".md": "text/markdown", ".markdown": "text/markdown", ".rst": "text/x-rst",
                 ".csv": "text/csv", ".log": "text/plain", ".py": "text/x-python", ".json": "application/json",
                 ".toml": "application/toml", ".yaml": "application/yaml", ".yml": "application/yaml",
                 ".sql": "application/sql", ".html": "text/html"}
PLANNED_SUFFIXES = {".pdf", ".docx", ".odt", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg"}
MAX_DOC_BYTES = 20 * 1024 * 1024
CHUNK_CHARS = 1200
OVERLAP_CHARS = 150

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


@dataclass
class Chunk:
    ord: int
    heading: str | None
    content: str
    start: int
    end: int


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[Chunk]:
    """Divide em fragmentos ≤ size respeitando parágrafos; títulos Markdown viram contexto do fragmento."""
    paras: list[tuple[int, int, str | None]] = []  # (início, fim, título vigente)
    heading = None
    pos = 0
    for block in re.split(r"(\n\s*\n)", text):
        start, end = pos, pos + len(block)
        pos = end
        if not block.strip():
            continue
        first = block.strip().splitlines()[0]
        h = _HEADING.match(first)
        if h:
            heading = h.group(2)
        paras.append((start, end, heading))
    chunks: list[Chunk] = []
    cur_s = cur_e = None
    cur_h = None

    def flush():
        nonlocal cur_s, cur_e
        if cur_s is not None:
            body = text[cur_s:cur_e].strip()
            if body:
                chunks.append(Chunk(len(chunks), cur_h, body, cur_s, cur_e))
        cur_s = cur_e = None

    for s, e, h in paras:
        while e - s > size:  # parágrafo gigante: corta em janelas
            flush()
            cut = text.rfind(" ", s, s + size)
            cut = cut if cut > s + size // 2 else s + size
            chunks.append(Chunk(len(chunks), h, text[s:cut].strip(), s, cut))
            s = max(cut - overlap, s + 1)
        if cur_s is None:
            cur_s, cur_e, cur_h = s, e, h
        elif e - cur_s <= size and h == cur_h:
            cur_e = e
        else:
            prev_end = cur_e
            flush()
            # sobreposição: começa um pouco antes, no limite de palavra
            ov = max(s - overlap, prev_end - overlap, 0)
            sp = text.find(" ", ov, s)
            cur_s = s if (sp == -1 or h != chunks[-1].heading) else sp + 1
            cur_e, cur_h = e, h
    flush()
    return [c for c in chunks if c.content]


@dataclass
class Retrieved:
    label: str  # D1, D2… (rótulo de citação na resposta)
    chunk_id: str
    document_id: str
    title: str
    heading: str | None
    ord: int
    content: str
    score: float
    matched: int

    def citation(self) -> dict:
        return {"label": self.label, "document_id": self.document_id, "title": self.title,
                "chunk_id": self.chunk_id, "ord": self.ord, "heading": self.heading}


class KnowledgeStore:
    def __init__(self, db: Database, audit: AuditLog):
        self.db = db
        self.audit = audit

    # ------------------------------------------------------------------ ingestão
    def ingest_file(self, user_id: str, path: str | Path, *, title: str | None = None,
                    workspace_id: str = DEFAULT_WORKSPACE_ID) -> dict:
        p = Path(path).expanduser()
        if not p.is_file():
            raise NotFound(f"Arquivo não encontrado: {p}")
        suffix = p.suffix.lower()
        if suffix in PLANNED_SUFFIXES:
            raise InvalidRequest(f"Formato {suffix} ainda não suportado (extração planejada). Use texto/Markdown.",
                                 detail={"status": "Planejada"})
        if suffix not in TEXT_SUFFIXES:
            raise InvalidRequest(f"Formato {suffix or '(sem extensão)'} não suportado.")
        if p.stat().st_size > MAX_DOC_BYTES:
            raise InvalidRequest(f"Arquivo excede {MAX_DOC_BYTES // 1024**2} MiB.")
        raw = p.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        return self.ingest_text(user_id, text, title=title or p.name, mime=TEXT_SUFFIXES[suffix],
                                source_path=str(p.resolve()), workspace_id=workspace_id, raw=raw)

    def ingest_text(self, user_id: str, text: str, *, title: str, mime: str = "text/plain",
                    source_path: str | None = None, workspace_id: str = DEFAULT_WORKSPACE_ID,
                    raw: bytes | None = None) -> dict:
        text = text.replace("\r\n", "\n")
        if not text.strip():
            raise InvalidRequest("Documento vazio.")
        if redact_text(text) != text:
            self.audit.record(actor=user_id, action="knowledge.ingest", decision="deny",
                              detail={"title": title, "reason": "segredo detectado"})
            raise PolicyDenied("O documento contém credenciais/segredos; remova-os antes de indexar.")
        raw = raw if raw is not None else text.encode()
        sha = hashlib.sha256(raw).hexdigest()
        dup = self.db.one("SELECT id FROM documents WHERE user_id=? AND workspace_id=? AND sha256=? "
                          "AND status='active'", (user_id, workspace_id, sha))
        if dup:
            return self.get(dup["id"], user_id) | {"duplicate": True}
        chunks = chunk_text(text)
        did = new_id("doc")
        now = utc_now()
        with self.db.tx() as c:
            c.execute("DELETE FROM documents WHERE user_id=? AND workspace_id=? AND sha256=? AND status='removed'",
                      (user_id, workspace_id, sha))
            c.execute("INSERT INTO documents(id, user_id, workspace_id, title, source_path, sha256, mime, size_bytes,"
                      " chunk_count, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,'active',?)",
                      (did, user_id, workspace_id, title[:200], source_path, sha, mime, len(raw), len(chunks), now))
            for ch in chunks:
                c.execute("INSERT INTO document_chunks(id, document_id, ord, heading, content, char_start, char_end)"
                          " VALUES (?,?,?,?,?,?,?)",
                          (new_id("chk"), did, ch.ord, ch.heading, ch.content, ch.start, ch.end))
        self.audit.record(actor=user_id, action="knowledge.ingest", resource=did,
                          detail={"title": title, "sha256": sha, "chunks": len(chunks), "bytes": len(raw)})
        return self.get(did, user_id)

    # ------------------------------------------------------------------ gestão
    def get(self, document_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT * FROM documents WHERE id=? AND user_id=? AND status='active'",
                          (document_id, user_id))
        if not row:
            raise NotFound(f"Documento não encontrado: {document_id}")
        return dict(row)

    def list(self, user_id: str, workspace_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM documents WHERE user_id=? AND status='active'"
        params: list = [user_id]
        if workspace_id:
            sql += " AND workspace_id=?"
            params.append(workspace_id)
        return [dict(r) for r in self.db.query(sql + " ORDER BY created_at DESC", tuple(params))]

    def remove(self, document_id: str, user_id: str) -> None:
        """Remove documento e fragmentos (conteúdo apagado do índice)."""
        self.get(document_id, user_id)
        with self.db.tx() as c:
            c.execute("DELETE FROM document_chunks WHERE document_id=?", (document_id,))
            c.execute("UPDATE documents SET status='removed', chunk_count=0 WHERE id=?", (document_id,))
        self.audit.record(actor=user_id, action="knowledge.remove", resource=document_id)

    def has_documents(self, user_id: str, workspace_id: str = DEFAULT_WORKSPACE_ID) -> bool:
        return self.db.one("SELECT 1 FROM documents WHERE user_id=? AND workspace_id=? AND status='active' LIMIT 1",
                           (user_id, workspace_id)) is not None

    # ------------------------------------------------------------------ recuperação
    def retrieve(self, user_id: str, query: str, *, workspace_id: str = DEFAULT_WORKSPACE_ID, k: int = 4,
                 max_chars: int = 4800, min_matched: int | None = None) -> list[Retrieved]:
        ts = terms(query)
        if not ts:
            return []
        need = min_matched if min_matched is not None else (1 if len(ts) <= 2 else 2)
        rows = self.db.query(
            "SELECT c.id, c.document_id, c.ord, c.heading, c.content, d.title, bm25(chunks_fts, 1.0, 0.5) AS score"
            " FROM chunks_fts JOIN document_chunks c ON c.rowid = chunks_fts.rowid"
            " JOIN documents d ON d.id = c.document_id"
            " WHERE chunks_fts MATCH ? AND d.user_id=? AND d.workspace_id=? AND d.status='active'"
            " ORDER BY score LIMIT ?",
            (fts_or_query(ts), user_id, workspace_id, k * 4))
        out: list[Retrieved] = []
        used = 0
        for r in rows:
            n = matched_terms(ts, (r["heading"] or "") + " " + r["content"])
            if n < need or used + len(r["content"]) > max_chars:
                continue
            out.append(Retrieved(f"D{len(out) + 1}", r["id"], r["document_id"], r["title"], r["heading"], r["ord"],
                                 r["content"], float(r["score"]), n))
            used += len(r["content"])
            if len(out) >= k:
                break
        return out

    def chunk(self, chunk_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT c.*, d.title, d.source_path FROM document_chunks c JOIN documents d"
                          " ON d.id=c.document_id WHERE c.id=? AND d.user_id=?", (chunk_id, user_id))
        if not row:
            raise NotFound(f"Fragmento não encontrado: {chunk_id}")
        return dict(row)
