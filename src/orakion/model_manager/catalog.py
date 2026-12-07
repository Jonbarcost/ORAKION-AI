"""Catálogo de modelos: importação local verificada, seleção, verificação, remoção."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from orakion.errors import InvalidRequest, ModelIntegrityError, NoModelAvailable, NotFound, PolicyDenied
from orakion.guardian.audit import AuditLog
from orakion.inference.profiles import detect_family
from orakion.model_manager.manifest import ModelManifest, check_magic, read_gguf_metadata
from orakion.storage.db import Database
from orakion.util import new_id, sha256_file, utc_now

VALID_ROLES = {"general", "reasoning", "code", "planning", "document", "vision", "tools", "fallback"}
VALID_TIERS = {"lite", "standard", "professional", "enterprise"}
_SHARD = re.compile(r"^(?P<base>.+)-(?P<idx>\d{5})-of-(?P<n>\d{5})\.gguf$")


def shard_siblings(first: Path) -> list[Path]:
    """Para GGUF fragmentado (`-00001-of-0000N.gguf`), retorna os demais fragmentos; exige todos presentes."""
    m = _SHARD.match(first.name)
    if not m:
        return []
    if m["idx"] != "00001":
        raise InvalidRequest("Importe o primeiro fragmento (-00001-of-...).")
    n = int(m["n"])
    out = []
    for i in range(2, n + 1):
        p = first.with_name(f"{m['base']}-{i:05d}-of-{m['n']}.gguf")
        if not p.is_file() or p.is_symlink():
            raise InvalidRequest(f"Fragmento ausente: {p.name}")
        out.append(p)
    return out



def is_embedding(m: ModelManifest) -> bool:
    return "embedding" in (m.roles or [])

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

    def ready_models(self, *, include_embedding: bool = False) -> list[ModelManifest]:
        """Modelos prontos para conversa. Modelos de embedding (busca semântica) só com include_embedding."""
        out = [self._row_to_manifest(r) for r in
               self.db.query("SELECT * FROM model_manifests WHERE status = 'ready' ORDER BY size_bytes DESC")]
        return out if include_embedding else [m for m in out if not is_embedding(m)]

    def embedding_model(self) -> ModelManifest | None:
        """Modelo local de embeddings para a busca semântica (o menor pronto), se instalado."""
        embs = [m for m in self.ready_models(include_embedding=True) if is_embedding(m)]
        return min(embs, key=lambda m: m.size_bytes) if embs else None

    # ------------------------------------------------------------------
    def import_file(self, path: Path | str, *, license: str, source: str, name: str | None = None,
                    expected_sha256: str | None = None, copy: bool = True, license_url: str | None = None,
                    source_revision: str | None = None, redistribution_allowed: bool | None = None,
                    actor: str = "usr_local", roles: list[str] | None = None, tier: str | None = None,
                    mmproj: Path | str | None = None) -> ModelManifest:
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
        if meta.get("type") == "mmproj":
            raise InvalidRequest("Arquivo é um projetor visual (mmproj); importe-o com --mmproj junto do modelo.")
        extra: list[tuple[str, Path]] = [("shard", p) for p in shard_siblings(src)]
        if mmproj:
            mp = Path(mmproj)
            if mp.is_symlink() or not mp.is_file():
                raise InvalidRequest(f"Projetor visual inválido: {mp}")
            check_magic(mp)
            extra.append(("mmproj", mp))
        extra_meta = []
        for kind, p in extra:
            check_magic(p)
            extra_meta.append({"kind": kind, "name": p.name, "sha256": sha256_file(p), "size_bytes": p.stat().st_size,
                               "src": p})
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
            for e in extra_meta:
                target = self.models_dir / f"{digest[:16]}-{e['name']}" if e["kind"] == "mmproj" else \
                    dest.parent / e["name"].replace(src.name.split("-00001-of-")[0], dest.name.split("-00001-of-")[0])
                tmp2 = target.with_suffix(target.suffix + ".partial")
                shutil.copyfile(e["src"], tmp2)
                if sha256_file(tmp2) != e["sha256"]:
                    tmp2.unlink(missing_ok=True)
                    raise ModelIntegrityError(f"Cópia divergente: {e['name']}")
                os.replace(tmp2, target)
                e["path"] = str(target)
        for e in extra_meta:
            e.setdefault("path", str(Path(e["src"]).resolve()))
            e.pop("src", None)

        mid = existing["id"] if existing else new_id("mdl")
        family = detect_family(meta.get("architecture"), meta.get("name"))
        total_size = src.stat().st_size + sum(e["size_bytes"] for e in extra_meta if e["kind"] == "shard")
        arch_meta = {k: meta.get(k) for k in ("n_layers", "n_embd", "n_head", "n_head_kv", "key_length",
                                              "value_length", "expert_count", "expert_used_count",
                                              "full_attention_interval", "sliding_window", "n_params")}
        auto_roles = roles or (["general"] + (["vision"] if any(e["kind"] == "mmproj" for e in extra_meta) else []))
        manifest = ModelManifest(
            id=mid, name=name or meta.get("name") or src.stem, architecture=meta.get("architecture"),
            parameters=meta.get("parameters"), quantization=meta.get("quantization"),
            context_length=meta.get("context_length"), tokenizer=meta.get("tokenizer"),
            chat_template=bool(meta.get("chat_template")), sha256=digest, size_bytes=total_size,
            family=family, tier=tier, roles=auto_roles, architecture_meta=arch_meta, extra_files=extra_meta,
            license=license, license_url=license_url, source=source, source_revision=source_revision,
            redistribution_allowed=redistribution_allowed, file_path=str(dest), managed=copy,
            imported_at=utc_now(),
            requirements={"min_ram_gib_cpu_ctx4096": round(total_size / 1024**3 + 1.1, 1)},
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
            if not is_embedding(manifest) and not c.execute(
                    "SELECT 1 FROM model_manifests WHERE selected=1").fetchone():
                c.execute("UPDATE model_manifests SET selected=1 WHERE id=?", (mid,))
        self._audit("model.import", "allow", mid, "succeeded",
                    {"sha256": digest, "license": license, "source": source, "managed": copy}, actor)
        return self.get(mid)

    def select(self, model_id: str, actor: str = "usr_local") -> ModelManifest:
        if self.status(model_id) != "ready":
            raise InvalidRequest("Somente modelos com status 'ready' podem ser selecionados.")
        if is_embedding(self.get(model_id)):
            raise InvalidRequest("Modelos de embedding servem à busca semântica e não atendem conversas.")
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
            ok = actual == m.sha256 and all(
                Path(e["path"]).is_file() and sha256_file(e["path"]) == e["sha256"] for e in m.extra_files)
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
            for e in m.extra_files:
                q = Path(e.get("path", ""))
                if q.is_file() and q.resolve().parent == self.models_dir.resolve():
                    q.unlink()
        self.db.execute("UPDATE model_manifests SET status='removed', selected=0 WHERE id=?", (model_id,))
        self._audit("model.remove", "allow", model_id, "succeeded", {"deleted_file": delete_file and m.managed},
                    actor)

    def update_profile(self, model_id: str, *, roles: list[str] | None = None,
                       tier: str | None = None) -> ModelManifest:
        m = self.get(model_id)
        if roles is not None:
            bad = set(roles) - VALID_ROLES
            if bad:
                raise InvalidRequest(f"Papéis inválidos: {sorted(bad)}. Válidos: {sorted(VALID_ROLES)}")
            m.roles = roles
        if tier is not None:
            if tier not in VALID_TIERS:
                raise InvalidRequest(f"Nível inválido: {tier}")
            m.tier = tier
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.profile", "allow", model_id, "succeeded", {"roles": m.roles, "tier": m.tier})
        return m

    def attach_evaluation(self, model_id: str, report: dict) -> ModelManifest:
        """Anexa um relatório real do ORAKION LAB. Recusa relatório de outro arquivo (SHA-256 diferente)."""
        m = self.get(model_id)
        if report.get("model", {}).get("sha256") != m.sha256:
            raise ModelIntegrityError("Relatório do LAB pertence a outro arquivo de modelo (SHA-256 diverge).")
        if not report.get("total"):
            raise InvalidRequest("Relatório sem cenários executados.")
        m.evaluation = merge_evaluation(m.evaluation, report)
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.evaluation", "allow", model_id, "attached", {"label": report.get("label"),
                                                                        "pass_rate": report["pass_rate"]})
        return m

    def decide(self, model_id: str, decision: str, justification: str, actor: str = "usr_local") -> ModelManifest:
        """Aprovação/rejeição é decisão humana registrada; aprovação exige avaliação real no LAB (dev + holdout)."""
        if decision not in ("approved", "rejected"):
            raise InvalidRequest("Decisão deve ser 'approved' ou 'rejected'.")
        if not justification or len(justification.strip()) < 10:
            raise InvalidRequest("Justificativa obrigatória (mínimo 10 caracteres).")
        m = self.get(model_id)
        if decision == "approved":
            require_complete_evaluation(m, "Homologação")
            if not any(r.get("outcome") == "approved" for r in m.governance.get("reviews", [])):
                raise PolicyDenied("Homologação recusada: falta revisão independente registrada "
                                   "('orakion models review'). A autorização experimental não substitui a revisão.")
        m.evaluation = {**m.evaluation, "status": decision, "decided_by": actor, "decided_at": utc_now(),
                        "justification": justification.strip()}
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit(f"model.{decision}", "allow", model_id, decision, {"justification": justification[:200]}, actor)
        return m

    def authorize_experimental(self, model_id: str, justification: str, *, actor: str = "usr_local",
                               roles: list[str] | None = None, config: dict | None = None) -> ModelManifest:
        """Autorização EXPERIMENTAL supervisionada pelo proprietário: permite o uso no produto, sinalizado como
        experimental, sem homologar. Exige a mesma avaliação completa (dev + holdout) e respeita restrições."""
        if not justification or len(justification.strip()) < 10:
            raise InvalidRequest("Justificativa obrigatória (mínimo 10 caracteres).")
        m = self.get(model_id)
        if "lab_only" in m.governance.get("restrictions", []):
            raise PolicyDenied(f"{m.name} está restrito ao laboratório; não pode ser autorizado no produto.")
        require_complete_evaluation(m, "Autorização experimental")
        if roles is not None:
            bad = set(roles) - VALID_ROLES
            if bad:
                raise InvalidRequest(f"Papéis inválidos: {sorted(bad)}")
        auth = {"level": "experimental", "by": actor, "at": utc_now(), "justification": justification.strip(),
                "roles": roles or m.roles, "config": config or {}, "requires_before_homologation":
                ["revisão independente", "validação em hardware físico do proprietário"]}
        m.governance = {**m.governance, "authorization": auth}
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.authorize_experimental", "allow", model_id, "authorized",
                    {"justification": justification[:200], "config": auth["config"]}, actor)
        return m

    def revoke_authorization(self, model_id: str, justification: str, actor: str = "usr_local") -> ModelManifest:
        m = self.get(model_id)
        gov = {k: v for k, v in m.governance.items() if k != "authorization"}
        gov.setdefault("history", []).append({"revoked": m.governance.get("authorization"), "at": utc_now(),
                                               "by": actor, "justification": justification})
        m.governance = gov
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.revoke_authorization", "allow", model_id, "revoked", {"justification": justification},
                    actor)
        return m

    def restrict(self, model_id: str, restrictions: list[str], justification: str,
                 actor: str = "usr_local") -> ModelManifest:
        bad = set(restrictions) - VALID_RESTRICTIONS
        if bad:
            raise InvalidRequest(f"Restrições inválidas: {sorted(bad)}. Válidas: {sorted(VALID_RESTRICTIONS)}")
        m = self.get(model_id)
        gov = dict(m.governance)
        gov["restrictions"] = sorted(set(restrictions))
        gov["restrictions_reason"] = justification
        if "lab_only" in restrictions:
            gov.pop("authorization", None)
        m.governance = gov
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        if "lab_only" in restrictions:
            self.db.execute("UPDATE model_manifests SET selected=0 WHERE id=?", (model_id,))
        self._audit("model.restrict", "allow", model_id, "restricted", {"restrictions": gov["restrictions"]}, actor)
        return m

    def record_review(self, model_id: str, reviewer: str, outcome: str, notes: str) -> ModelManifest:
        """Revisão independente (pessoa ou agente diferente do implementador). Requisito da homologação."""
        if outcome not in ("approved", "changes_requested"):
            raise InvalidRequest("Resultado da revisão: 'approved' ou 'changes_requested'.")
        if not reviewer.strip() or not notes or len(notes.strip()) < 10:
            raise InvalidRequest("Revisor e notas (mínimo 10 caracteres) são obrigatórios.")
        m = self.get(model_id)
        reviews = [*m.governance.get("reviews", []), {"reviewer": reviewer.strip(), "outcome": outcome,
                                                       "notes": notes.strip(), "at": utc_now()}]
        m.governance = {**m.governance, "reviews": reviews}
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.review", "allow", model_id, outcome, {"reviewer": reviewer}, reviewer)
        return m

    def apply_versioned_manifest(self, model_id: str, versioned: dict) -> ModelManifest:
        """Aplica avaliações e governança de um manifesto versionado (models/manifests) do MESMO arquivo."""
        m = self.get(model_id)
        if versioned.get("sha256") != m.sha256:
            raise ModelIntegrityError("Manifesto versionado pertence a outro arquivo (SHA-256 diverge).")
        if versioned.get("evaluation", {}).get("runs"):
            ev = {**m.evaluation, "runs": versioned["evaluation"]["runs"]}
            if ev.get("status") not in ("approved", "rejected"):
                ev["status"] = "evaluated"
            m.evaluation = ev
        if versioned.get("governance"):
            m.governance = versioned["governance"]
        for k in ("tier", "roles", "family"):
            if versioned.get(k):
                setattr(m, k, versioned[k])
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))
        self._audit("model.manifest_applied", "allow", model_id, "applied",
                    {"authorization": (m.governance.get("authorization") or {}).get("level"),
                     "restrictions": m.governance.get("restrictions", [])})
        return m

    def product_status(self, m: ModelManifest) -> str:
        """Rótulo para a interface: homologado | experimental | laboratório | avaliado | não avaliado."""
        if "lab_only" in m.governance.get("restrictions", []):
            return "laboratório"
        if m.evaluation.get("status") == "approved":
            return "homologado"
        if (m.governance.get("authorization") or {}).get("level") == "experimental":
            return "experimental"
        return "avaliado" if m.evaluation.get("status") == "evaluated" else "não avaliado"

    def add_benchmark(self, model_id: str, result: dict) -> None:
        m = self.get(model_id)
        m.benchmarks.append(result)
        self.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), model_id))

    def _audit(self, action, decision, resource, outcome, detail, actor="usr_local"):
        if self.audit:
            self.audit.record(actor=actor, action=action, decision=decision, resource=resource, outcome=outcome,
                              detail=detail)


VALID_RESTRICTIONS = {"lab_only", "no_tools"}


def require_complete_evaluation(m: ModelManifest, what: str) -> None:
    """Exige execuções COMPLETAS do LAB em dev e holdout (subconjuntos não contam)."""
    splits = {r.get("split") for r in m.evaluation.get("runs", []) if not r.get("subset")}
    if not {"dev", "holdout"} <= splits:
        raise PolicyDenied(f"{what} recusada: o modelo precisa de avaliação real e completa no LAB nos splits dev e "
                           "holdout. Modelos não avaliados não podem ser declarados aprovados.")


def summarize_run(report: dict) -> dict:
    """Resumo de um relatório do ORAKION LAB para o manifesto (sem as respostas)."""
    cfg = report.get("config", {})
    return {"label": report.get("label"), "lab_version": report.get("lab_version"),
            "scenario_sha256": report.get("scenario_sha256"), "grader_version": report.get("grader_version"),
            "split": cfg.get("split"), "thinking": cfg.get("thinking"),
            "effort": cfg.get("effort") if cfg.get("thinking") else None,
            "subset": bool(cfg.get("ids") or cfg.get("categories")),
            "run_at": report.get("run_at"), "passed": report["passed"], "total": report["total"],
            "pass_rate": report["pass_rate"], "wilson95": report.get("wilson95"),
            "by_category": {k: round(v["passed"] / v["total"], 3) for k, v in report["by_category"].items()},
            "gen_tps_mean": report.get("gen_tps_mean"), "latency_p50_s": report["latency_s"]["p50"],
            "peak_rss_gib": report.get("peak_rss_gib"), "hardware": report.get("hardware")}


def merge_evaluation(evaluation: dict, report: dict) -> dict:
    """Anexa (ou substitui, pelo rótulo) uma execução. Nunca aprova: o status vai no máximo a 'evaluated'."""
    run = summarize_run(report)
    runs = [r for r in evaluation.get("runs", []) if (r.get("label"), r.get("split")) != (run["label"], run["split"])]
    runs.append(run)
    status = evaluation.get("status")
    return {**evaluation, "runs": runs, "status": status if status in ("approved", "rejected") else "evaluated"}
