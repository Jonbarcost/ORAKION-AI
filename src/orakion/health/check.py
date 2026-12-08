"""Diagnóstico de saúde (orakion doctor / GET /v1/system/health)."""

from __future__ import annotations

import shutil
from pathlib import Path

import psutil

from orakion import __version__
from orakion.errors import NoModelAvailable
from orakion.guardian.network import offline_status

MIN_DISK_GIB = 2.0


def run_checks(ctx, deep: bool = False) -> dict:
    checks: list[dict] = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    try:
        ctx.db.validate()
        add("database", "ok", f"integridade ok ({ctx.config.db_path})")
    except Exception as e:  # noqa: BLE001
        add("database", "fail", str(e))

    v = ctx.audit.verify()
    add("audit_chain", "ok" if v.ok else "fail",
        f"{v.count} eventos íntegros" if v.ok else f"quebra no evento seq={v.first_bad_seq}: {v.reason}")

    eh = ctx.engine.health()
    if eh.get("engine") == "indisponível":
        add("engine", "fail", eh.get("reason"))
    elif str(eh.get("version", "")).startswith("indisponível"):
        add("engine", "fail", f"o motor não executa: {eh.get('version')}")
    else:
        res = eh.get("resident") or []
        add("engine", "ok", f"{eh.get('version')} | {len(res)} modelo(s) residente(s) | orçamento RAM "
                            f"{eh.get('ram_budget_gib')} GiB, VRAM {eh.get('vram_budget_gib')} GiB")

    try:
        m = ctx.catalog.selected()
        p = Path(m.file_path or "")
        if not p.is_file():
            add("model", "fail", f"arquivo ausente: {p}")
        elif p.stat().st_size + sum(e["size_bytes"] for e in m.extra_files if e.get("kind") == "shard") \
                != m.size_bytes:
            add("model", "fail", "tamanho divergente do manifesto (corrompido?)")
        elif deep:
            r = ctx.catalog.verify(m.id)
            add("model", "ok" if r["ok"] else "fail", f"{m.name}: SHA-256 {'confere' if r['ok'] else 'DIVERGE'}")
        else:
            add("model", "ok", f"{m.name} ({m.quantization}, {m.size_bytes / 1024**3:.2f} GiB)")
    except NoModelAvailable as e:
        add("model", "fail", e.message)

    free = shutil.disk_usage(ctx.config.home).free / 1024**3
    add("disk", "ok" if free >= MIN_DISK_GIB else "warn", f"{free:.1f} GiB livres em {ctx.config.home}")
    vm = psutil.virtual_memory()
    add("memory", "ok" if vm.available / 1024**3 >= 2 else "warn",
        f"{vm.available / 1024**3:.1f} GiB disponíveis de {vm.total / 1024**3:.1f} GiB")
    off = offline_status()
    add("network_policy", "ok" if off["policy_blocks_egress"] else "warn", off["label"])

    overall = "fail" if any(c["status"] == "fail" for c in checks) else (
        "warn" if any(c["status"] == "warn" for c in checks) else "ok")
    return {"status": overall, "version": __version__, "checks": checks, "offline": off,
            "recovered_tasks": len(ctx.recovered_tasks)}
