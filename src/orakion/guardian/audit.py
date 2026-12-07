"""Trilha de auditoria encadeada por SHA-256.

Cada evento armazena prev_hash e hash = SHA256(prev_hash || JSON canônico do evento).
Qualquer alteração, remoção ou reordenação de eventos é detectada por verify().
Limite conhecido: quem tem escrita no banco pode recalcular toda a cadeia; ancoragem
externa (HMAC com chave no cofre do SO) está planejada (ver SECURITY.md).
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass

from orakion.guardian.redact import redact
from orakion.storage.db import Database
from orakion.util import canonical_json, new_id, utc_now

GENESIS = "0" * 64


def _event_hash(prev_hash: str, fields: dict) -> str:
    return hashlib.sha256((prev_hash + canonical_json(fields)).encode("utf-8")).hexdigest()


@dataclass
class VerifyResult:
    ok: bool
    count: int
    first_bad_seq: int | None = None
    reason: str | None = None


class AuditLog:
    def __init__(self, db: Database):
        self.db = db
        self._lock = threading.Lock()

    def record(self, *, actor: str, action: str, decision: str = "allow", resource: str | None = None,
               outcome: str | None = None, correlation_id: str | None = None, detail: dict | None = None) -> str:
        detail_json = canonical_json(redact(detail or {}))
        with self._lock, self.db.tx() as c:
            row = c.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
            prev = row[0] if row else GENESIS
            fields = {
                "id": new_id("aud"), "at": utc_now(), "actor": actor, "action": action, "resource": resource,
                "decision": decision, "outcome": outcome, "correlation_id": correlation_id,
                "detail_json": detail_json,
            }
            h = _event_hash(prev, fields)
            c.execute(
                "INSERT INTO audit_events(id, at, actor, action, resource, decision, outcome, correlation_id,"
                " detail_json, prev_hash, hash) VALUES (:id,:at,:actor,:action,:resource,:decision,:outcome,"
                ":correlation_id,:detail_json,:prev,:hash)",
                {**fields, "prev": prev, "hash": h},
            )
            return fields["id"]

    def verify(self) -> VerifyResult:
        prev = GENESIS
        n = 0
        for r in self.db.query("SELECT * FROM audit_events ORDER BY seq"):
            n += 1
            fields = {k: r[k] for k in ("id", "at", "actor", "action", "resource", "decision", "outcome",
                                        "correlation_id", "detail_json")}
            if r["prev_hash"] != prev:
                return VerifyResult(False, n, r["seq"], "prev_hash não corresponde (evento removido/reordenado)")
            if _event_hash(prev, fields) != r["hash"]:
                return VerifyResult(False, n, r["seq"], "hash não corresponde (conteúdo adulterado)")
            prev = r["hash"]
        return VerifyResult(True, n)

    def tail(self, limit: int = 50) -> list[dict]:
        rows = self.db.query("SELECT * FROM audit_events ORDER BY seq DESC LIMIT ?", (limit,))
        out = []
        for r in rows:
            d = dict(r)
            d["detail"] = json.loads(d.pop("detail_json"))
            out.append(d)
        return out
