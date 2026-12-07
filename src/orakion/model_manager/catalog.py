"""Catálogo de modelos: importação local verificada, seleção, verificação, remoção."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from orakion.errors import InvalidRequest, ModelIntegrityError, NoModelAvailable, NotFound
from orakion.guardian.audit import AuditLog
from orakion.model_manager.manifest import ModelManifest, check_magic, read_gguf_metadata
from orakion.storage.db import Database
from orakion.util import new_id, sha256_file, utc_now


class ModelCatalog:
    def __init__(self, db: Database, models_dir: Path, audit: AuditLog | None = None):
        self.db = db
        self.models_dir = models_dir
        self.audit = audit

    # ------------------------------------------------------------------
    def _row_to_manifest(self, row) -> ModelManifest:
        m = ModelManifest.model_validate_json(row["manifest_json"])
        m.id = row["id"]
        m.file_path = row["file_path"]
        return m

    def list(self, include_removed: bool = False) -> list[dict]:
        rows = self.db.query(
            "SELECT * FROM model_manifests" + ("" if include_removed else " WHERE status != 'removed'")
            + " ORDER BY imported_at"
        )
        return [{"id": r["id"], "name": r["name"], "status": r["status"], "selected": bool(r["selected"]),
                 "size_bytes": r["size_bytes"], "sha256": r["sha256"],
                 "manifest": json.loads(r["manifest_json"])} for r in rows]

    def get(self, model_id: str) -> ModelManifest:
        row = self.db.one("SELECT * FROM model_manifests WHERE id = ?", (model_id,))
        if not row:
            raise NotFound(f"Modelo não encontrado: {model_id}")
        return self._row_to_manifest(row)

    def status(self, model_id: str) -> str:
        row = self.db.one("SELECT status FROM model_manifests WHERE id = ?", (model_id,))
        if not row:
            raise NotFound(f"Modelo não encontrado: {model_id}")
        return row["status"]

    def selected(self) -> ModelManifest:
        row = self.db.one("SELECT * FROM model_manifests WHERE selected = 1 AND status = 'ready'")
        if not row:
            raise NoModelAvailable(
                "Nenhum modelo selecionado e pronto. Importe um GGUF com 'orakion models import' e selecione-o."
            )
        return self._row_to_manifest(row)

    def ready_models(self) -> list[ModelManifest]:
        return [self._row_to_manifest(r) for r in
                self.db.query("SELECT * FROM model_manifests WHERE status = 'ready' ORDER BY size_bytes DESC")]

    # ------------------------------------------------------------------
    def import_file(self, path: Path | str, *, license: str, source: str, name: str | None = None,
                    expected_sha256: str | None = None, copy: bool = True, license_url: str | None = None,
                    source_revision: str | None = None, redistribution_allowed: bool | None = None,
                    actor: str = "usr_local") -> ModelManifest:
        src = Path(path)
        if src.is_symlink():
            raise InvalidRequest("Importação de link simbólico recusada; informe o arquivo real.")
        if not src.is_file():
            raise InvalidRequest(f"Arquivo não encontrado: {src}")
        if not license or not license.strip():
            raise InvalidRequest("Licença obrigatória (SPDX ou 'unknown').")
        check_magic(src)
        digest = sha256_file(src)
        if expected_sha256 and digest.lower() != expected_sha256.lower():
            self._audit("model.import", "deny", str(src.name), "integrity_mismatch",
                        {"expected": expected_sha256, "actual": digest})
            raise ModelIntegrityError("SHA-256 não corresponde ao esperado: arquivo corrompido ou adulterado.",
                                      detail={"expected": expected_sha256, "actual": digest})
        existing = self.db.one("SELECT * FROM model_manifests WHERE sha256 = ?", (digest,))
        if existing and existing["status"] != "removed":
            return self._row_to_manifest(existing)

        meta = read_gguf_metadata(src)
        dest = src.resolve()
        if copy:
            self.models_dir.mkdir(parents=True, exist_ok=True)
            dest = self.models_dir / f"{digest[:16]}-{src.name}"
            tmp = dest.with_suffix(dest.suffix + ".partial")
            shutil.copyfile(src, tmp)
            if sha256_file(tmp) != digest:
                tmp.unlink(missing_ok=True)
                raise ModelIntegrityError("Cópia divergente do original (falha de E/S).")
            os.replace(tmp, dest)

        mid = existing["id"] if existing else new_id("mdl")
        manifest = ModelManifest(
            id=mid, name=name or meta.get("name") or src.stem, architecture=meta.get("architecture"),
            parameters=meta.get("parameters"), quantization=meta.get("quantization"),
            context_length=meta.get("context_length"), tokenizer=meta.get("tokenizer"),
            chat_template=bool(meta.get("chat_template")), sha256=digest, size_bytes=src.stat().st_size,
            license=license, license_url=license_url, source=source, source_revision=source_revision,
            redistribution_allowed=redistribution_allowed, file_path=str(dest), managed=copy,
            imported_at=utc_now(),
            requirements={"min_ram_gib": round(src.stat().st_size / 1024**3 * 1.1 + 1.0, 1)},
        )
        if meta.get("license") and meta["license"] != license:
            manifest.notes.append(f"Licença declarada no GGUF: {meta['license']}")
        with self.db.tx() as c:
            if existing:
                c.execute("UPDATE model_manifests SET status='ready', file_path=?, manifest_json=?, imported_at=?"
                          " WHERE id=?", (str(dest), manifest.model_dump_json(), manifest.imported_at, mid))
            else:
                c.execute(
                    "INSERT INTO model_manifests(id, name, sha256, file_path, size_bytes, status, selected,"
                    " imported_at, manifest_json) VALUES (?,?,?,?,?,'ready',0,?,?)",
                    (mid, manifest.name, digest, str(dest), manifest.size_bytes, manifest.imported_at,
                     manifest.model_dump_json()),
                )
            if not c.execute("SELECT 1 FROM model_manifests WHERE selected=1").fetchone():
                c.execute("UPDATE model_manifests SET selected=1 WHERE id=?", (mid,))
        self._audit("model.import", "allow", mid, "succeeded",
                    {"sha256": digest, "license": license, "source": source, "managed": copy}, actor)
        return self.get(mid)

    def select(self, model_id: str, actor: str = "usr_local") -> ModelManifest:
        if self.status(model_id) != "ready":
            raise InvalidRequest("Somente modelos com status 'ready' podem ser selecionados.")
        with self.db.tx() as c:
            prev = c.execute("SELECT id FROM model_manifests WHERE selected=1").fetchone()
            c.execute("UPDATE model_manifests SET selected=0")
            c.execute("UPDATE model_manifests SET selected=1 WHERE id=?", (model_id,))
        self._audit("model.select", "allow", model_id, "succeeded", {"previous": prev[0] if prev else None}, actor)
        return self.get(model_id)

    def verify(self, model_id: str) -> dict:
        m = self.get(model_id)
        p = Path(m.file_path or "")
        if not p.is_file():
            new_status, ok, actual = "missing", False, None
        else:
            actual = sha256_file(p)
            ok = actual == m.sha256
            new_status = "ready" if ok else "corrupt"
        self.db.execute("UPDATE model_manifests SET status=? WHERE id=? AND status != 'removed'",
                        (new_status, model_id))
        if not ok:
            self.db.execute("UPDATE model_manifests SET selected=0 WHERE id=?", (model_id,))
        self._audit("model.verify", "allow", model_id, new_status, {"expected": m.sha256, "actual": actual})
        return {"id": model_id, "ok": ok, "status": new_status, "expected": m.sha256, "actual": actual}

    def remove(self, model_id: str, delete_file: bool = True, actor: str = "usr_local") -> None:
        m = self.get(model_id)
        if delete_file and m.managed and m.file_path:
            p = Path(m.file_path)
            if p.is_file() and p.resolve().parent == self.models_dir.resolve():
                p.unlink()
        self.db.execute("UPDATE model_manifests SET status='removed', selected=0 WHERE id=?", (model_id,))
        self._audit("model.remove", "allow", model_id, "succeeded", {"deleted_file": delete_file and m.managed},
                    actor)

    def add_benchmark(self, model_id: str, result: dict) -> None:
        m = self.get(model_id)
        m.benchmarks.append(result)
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))

    def _audit(self, action, decision, resource, outcome, detail, actor="usr_local"):
        if self.audit:
            self.audit.record(actor=actor, action=action, decision=decision, resource=resource, outcome=outcome,
                              detail=detail)
