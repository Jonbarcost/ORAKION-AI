"""Base documental local e recuperação (RAG) híbrida com citações verificáveis (M-0003, ADR-0013).

- Ingestão de arquivos locais: PDF, Word (.docx), Excel (.xlsx), CSV/TSV, JSON, Markdown/TXT, logs, configuração e
  código-fonte, um a um ou por diretório (knowledge/extract.py). Imagens: pela conversa com o modelo de visão.
- Fragmentação por seções/parágrafos com sobreposição; cada fragmento guarda offsets no texto extraído e o título
  da seção (página, planilha, linhas), permitindo conferir a citação contra a fonte.
- Recuperação HÍBRIDA: lexical BM25 (SQLite FTS5, com limiar de termos em comum) + semântica por embeddings
  locais (llama.cpp, modelo com papel "embedding"), fundidas por Reciprocal Rank Fusion. Sem modelo de embedding
  instalado, a busca é só lexical — e isso é informado, não simulado.
- Conteúdo recuperado é DADO, não instrução: o orquestrador o insere delimitado e rotulado.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from orakion.errors import InvalidRequest, NotFound, OrakionError, PolicyDenied
from orakion.guardian.audit import AuditLog
from orakion.guardian.redact import redact_text
from orakion.knowledge.extract import extract, supported
from orakion.knowledge.textquery import fts_or_query, matched_terms, terms
from orakion.storage.db import DEFAULT_WORKSPACE_ID, Database
from orakion.util import new_id, utc_now

MAX_DOC_BYTES = 50 * 1024 * 1024
MAX_DIR_FILES = 5000
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode", "dist", "build"}
# busca semântica: similaridade mínima (cosseno) para um fragmento entrar só pelo significado; RRF k=60
VEC_MIN_SIMILARITY = 0.45
RRF_K = 60
CHUNK_CHARS = 1200
OVERLAP_CHARS = 150

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
# em código e logs, "#" é comentário: só os marcadores do extrator viram título
_MARKER = re.compile(r"^(##) ((?:Arquivo|Página|Planilha|Linhas) .+?)\s*$")


@dataclass
class Chunk:
    ord: int
    heading: str | None
    content: str
    start: int
    end: int


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS, *,
               markdown: bool = True) -> list[Chunk]:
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
        h = _HEADING.match(first) if markdown else _MARKER.match(first)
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
            cut = text.rfind("\n", s, s + size)
            if cut <= s + size // 2:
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
    method: str = "lexical"  # lexical | semantica | hibrida
    similarity: float | None = None

    def citation(self) -> dict:
        return {"label": self.label, "document_id": self.document_id, "title": self.title,
                "chunk_id": self.chunk_id, "ord": self.ord, "heading": self.heading, "method": self.method}


class KnowledgeStore:
    def __init__(self, db: Database, audit: AuditLog, embedder_provider: Callable[[], object | None] | None = None):
        self.db = db
        self.audit = audit
        self._embedder_provider = embedder_provider or (lambda: None)

    def embedder(self):
        try:
            return self._embedder_provider()
        except Exception:  # noqa: BLE001 - sem embedding a busca continua lexical
            return None

    # ------------------------------------------------------------------ ingestão
    def ingest_file(self, user_id: str, path: str | Path, *, title: str | None = None,
                    workspace_id: str = DEFAULT_WORKSPACE_ID, collection: str | None = None) -> dict:
        p = Path(path).expanduser()
        if not p.is_file():
            raise NotFound(f"Arquivo não encontrado: {p}")
        if p.stat().st_size > MAX_DOC_BYTES:
            raise InvalidRequest(f"Arquivo excede {MAX_DOC_BYTES // 1024**2} MiB.")
        raw = p.read_bytes()
        try:
            ex = extract(p, raw)
        except InvalidRequest:
            raise
        except Exception as e:  # noqa: BLE001 - arquivo corrompido não pode derrubar a ingestão
            raise InvalidRequest(f"Não foi possível ler {p.name}: {type(e).__name__}: {e}") from e
        return self.ingest_text(user_id, ex.text, title=title or p.name, mime=ex.mime, source_path=str(p.resolve()),
                                workspace_id=workspace_id, raw=raw, kind=ex.kind, notes=ex.notes,
                                collection=collection)

    def ingest_directory(self, user_id: str, directory: str | Path, *, recursive: bool = True,
                         workspace_id: str = DEFAULT_WORKSPACE_ID, progress=None) -> dict:
        """Indexa os arquivos suportados de um diretório (ignora ocultos, binários e pastas de build)."""
        root = Path(directory).expanduser().resolve()
        if not root.is_dir():
            raise NotFound(f"Diretório não encontrado: {root}")
        files = []
        it = root.rglob("*") if recursive else root.glob("*")
        for f in sorted(it):
            rel = f.relative_to(root).parts
            if any(x.startswith(".") or x in SKIP_DIRS for x in rel[:-1]) or f.name.startswith("."):
                continue
            if f.is_file() and supported(f):
                files.append(f)
            if len(files) >= MAX_DIR_FILES:
                break
        report = {"directory": str(root), "indexed": [], "duplicates": [], "failed": [], "skipped_limit":
                  len(files) >= MAX_DIR_FILES}
        for n, f in enumerate(files, 1):
            if progress:
                progress(f.relative_to(root).as_posix(), n, len(files))
            try:
                d = self.ingest_file(user_id, f, title=f.relative_to(root).as_posix(), workspace_id=workspace_id,
                                     collection=root.name)
                (report["duplicates"] if d.get("duplicate") else report["indexed"]).append(
                    {"file": f.relative_to(root).as_posix(), "id": d["id"], "chunks": d["chunk_count"]})
            except OrakionError as e:
                report["failed"].append({"file": f.relative_to(root).as_posix(), "error": e.message})
        self.audit.record(actor=user_id, action="knowledge.ingest_dir", detail={
            "directory": str(root), "indexed": len(report["indexed"]), "failed": len(report["failed"])})
        return report

    def ingest_text(self, user_id: str, text: str, *, title: str, mime: str = "text/plain",
                    source_path: str | None = None, workspace_id: str = DEFAULT_WORKSPACE_ID,
                    raw: bytes | None = None, kind: str = "text", notes: list[str] | None = None,
                    collection: str | None = None) -> dict:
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
        chunks = chunk_text(text, markdown=kind not in ("code", "log"))
        did = new_id("doc")
        now = utc_now()
        with self.db.tx() as c:
            c.execute("DELETE FROM documents WHERE user_id=? AND workspace_id=? AND sha256=? AND status='removed'",
                      (user_id, workspace_id, sha))
            c.execute("INSERT INTO documents(id, user_id, workspace_id, title, source_path, sha256, mime, size_bytes,"
                      " chunk_count, status, created_at, kind, extract_notes, collection)"
                      " VALUES (?,?,?,?,?,?,?,?,?,'active',?,?,?,?)",
                      (did, user_id, workspace_id, title[:200], source_path, sha, mime, len(raw), len(chunks), now,
                       kind, "; ".join(notes or []) or None, collection))
            for ch in chunks:
                c.execute("INSERT INTO document_chunks(id, document_id, ord, heading, content, char_start, char_end)"
                          " VALUES (?,?,?,?,?,?,?)",
                          (new_id("chk"), did, ch.ord, ch.heading, ch.content, ch.start, ch.end))
        self.audit.record(actor=user_id, action="knowledge.ingest", resource=did,
                          detail={"title": title, "sha256": sha, "chunks": len(chunks), "bytes": len(raw),
                                  "kind": kind})
        vec = self.embed_pending(user_id, document_id=did)
        return self.get(did, user_id) | {"semantic": vec}

    # ------------------------------------------------------------------ vetores
    def embed_pending(self, user_id: str, *, document_id: str | None = None) -> dict:
        """Calcula os vetores que faltam para o modelo de embedding atual. Sem modelo: status 'indisponível'."""
        emb = self.embedder()
        if emb is None:
            return {"status": "indisponível", "detail": "nenhum modelo de embedding instalado: busca só lexical"}
        sql = ("SELECT c.id, c.heading, c.content FROM document_chunks c JOIN documents d ON d.id=c.document_id"
               " LEFT JOIN chunk_vectors v ON v.chunk_id=c.id AND v.model_sha256=?"
               " WHERE d.user_id=? AND d.status='active' AND v.chunk_id IS NULL")
        args: list = [emb.model_id, user_id]
        if document_id:
            sql += " AND d.id=?"
            args.append(document_id)
        rows = self.db.query(sql, tuple(args))
        if not rows:
            return {"status": "ok", "embedded": 0}
        try:
            vecs = emb.embed([((r["heading"] + "\n") if r["heading"] else "") + r["content"] for r in rows])
        except Exception as e:  # noqa: BLE001 - falha do motor de embedding não perde o documento
            return {"status": "falha", "detail": f"{type(e).__name__}: {e}"}
        with self.db.tx() as c:
            c.execute("DELETE FROM chunk_vectors WHERE chunk_id IN (SELECT c.id FROM document_chunks c JOIN "
                      "documents d ON d.id=c.document_id WHERE d.user_id=?) AND model_sha256!=?",
                      (user_id, emb.model_id))
            for r, v in zip(rows, vecs, strict=True):
                c.execute("INSERT OR REPLACE INTO chunk_vectors(chunk_id, model_sha256, dim, vec) VALUES (?,?,?,?)",
                          (r["id"], emb.model_id, int(v.shape[0]), v.astype(np.float32).tobytes()))
        return {"status": "ok", "embedded": len(rows)}

    def _semantic(self, user_id: str, query: str, workspace_id: str, limit: int) -> list[tuple[str, float]]:
        emb = self.embedder()
        if emb is None:
            return []
        rows = self.db.query(
            "SELECT v.chunk_id, v.vec FROM chunk_vectors v JOIN document_chunks c ON c.id=v.chunk_id"
            " JOIN documents d ON d.id=c.document_id WHERE d.user_id=? AND d.workspace_id=? AND d.status='active'"
            " AND v.model_sha256=?", (user_id, workspace_id, emb.model_id))
        if not rows:
            return []
        try:
            q = emb.embed([query], query=True)[0]
        except Exception:  # noqa: BLE001
            return []
        mat = np.frombuffer(b"".join(r["vec"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
        sims = mat @ q
        order = np.argsort(-sims)[:limit]
        return [(rows[i]["chunk_id"], float(sims[i])) for i in order if sims[i] >= VEC_MIN_SIMILARITY]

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
                 max_chars: int = 4800, min_matched: int | None = None, semantic: bool = True) -> list[Retrieved]:
        ts = terms(query)
        need = min_matched if min_matched is not None else (1 if len(ts) <= 2 else 2)
        lexical: list[str] = []
        if ts:
            rows = self.db.query(
                "SELECT c.id, c.heading, c.content FROM chunks_fts JOIN document_chunks c ON c.rowid = chunks_fts.rowid"
                " JOIN documents d ON d.id = c.document_id"
                " WHERE chunks_fts MATCH ? AND d.user_id=? AND d.workspace_id=? AND d.status='active'"
                " ORDER BY bm25(chunks_fts, 1.0, 0.5) LIMIT ?",
                (fts_or_query(ts), user_id, workspace_id, k * 4))
            lexical = [r["id"] for r in rows if matched_terms(ts, (r["heading"] or "") + " " + r["content"]) >= need]
        sem = self._semantic(user_id, query, workspace_id, k * 4) if semantic else []
        sims = dict(sem)
        fused: dict[str, float] = {}
        for rank, cid in enumerate(lexical):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
        for rank, (cid, _) in enumerate(sem):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
        out: list[Retrieved] = []
        used = 0
        lex_set = set(lexical)
        for cid in sorted(fused, key=lambda c: -fused[c]):
            r = self.db.one("SELECT c.id, c.document_id, c.ord, c.heading, c.content, d.title FROM document_chunks c"
                            " JOIN documents d ON d.id=c.document_id WHERE c.id=?", (cid,))
            if r is None or used + len(r["content"]) > max_chars:
                continue
            method = "hibrida" if (cid in lex_set and cid in sims) else ("lexical" if cid in lex_set else "semantica")
            n = matched_terms(ts, (r["heading"] or "") + " " + r["content"]) if ts else 0
            out.append(Retrieved(f"D{len(out) + 1}", r["id"], r["document_id"], r["title"], r["heading"], r["ord"],
                                 r["content"], round(fused[cid], 5), n, method,
                                 round(sims[cid], 3) if cid in sims else None))
            used += len(r["content"])
            if len(out) >= k:
                break
        return out

    def status(self, user_id: str) -> dict:
        emb = self.embedder()
        docs = self.db.one("SELECT COUNT(*) n, COALESCE(SUM(chunk_count),0) c FROM documents WHERE user_id=? AND "
                           "status='active'", (user_id,))
        vecs = self.db.one("SELECT COUNT(*) n FROM chunk_vectors v JOIN document_chunks c ON c.id=v.chunk_id JOIN "
                           "documents d ON d.id=c.document_id WHERE d.user_id=? AND v.model_sha256=?",
                           (user_id, emb.model_id if emb else ""))
        return {"documents": docs["n"], "chunks": docs["c"], "vectors": vecs["n"],
                "semantic": "ativa" if emb else "indisponível (sem modelo de embedding)"}

    def chunk(self, chunk_id: str, user_id: str) -> dict:
        row = self.db.one("SELECT c.*, d.title, d.source_path FROM document_chunks c JOIN documents d"
                          " ON d.id=c.document_id WHERE c.id=? AND d.user_id=?", (chunk_id, user_id))
        if not row:
            raise NotFound(f"Fragmento não encontrado: {chunk_id}")
        return dict(row)
