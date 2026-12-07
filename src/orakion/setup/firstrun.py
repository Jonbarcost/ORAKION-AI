"""Primeira execução: identificar o hardware, ajustar parâmetros, verificar motor e modelos, instalar o pacote
local de modelos e diagnosticar — sem configuração técnica manual.

Cada etapa registra o resultado (ok | aviso | falha) e nunca altera nada fora de ORAKION_HOME.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from orakion.config import app_dir
from orakion.util import utc_now

Step = Callable[[str, str, str], None]  # (etapa, status, detalhe)
STATE_FILE = "firstrun.json"


@dataclass
class FirstRunResult:
    done: bool
    steps: list[dict] = field(default_factory=list)
    plan: dict = field(default_factory=dict)
    models: list[dict] = field(default_factory=list)
    at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        return asdict(self)


def state_path(home: Path) -> Path:
    return home / "data" / STATE_FILE


def needs_first_run(home: Path) -> bool:
    return not state_path(home).is_file()


def find_model_pack(home: Path) -> Path | None:
    """Procura o pacote de modelos: variável ORAKION_MODEL_PACK, pasta 'models' da instalação ou de ORAKION_HOME."""
    cands = []
    if os.environ.get("ORAKION_MODEL_PACK"):
        cands.append(Path(os.environ["ORAKION_MODEL_PACK"]))
    d = app_dir()
    if d:
        cands += [d / "models", d.parent / "ORAKION-Modelos"]
    cands += [home / "model-pack"]
    return next((c for c in cands if (c / "pack.json").is_file()), None)


def write_engine_config(home: Path, overrides: dict) -> None:
    """Grava a seção [engine] ajustada ao hardware sem sobrescrever o que o usuário já definiu."""
    path = home / "config.toml"
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    if "[engine]" in existing:
        return
    lines = ["", "# Ajustado automaticamente ao hardware na primeira execução (orakion setup).", "[engine]"]
    lines += [f"{k} = {v}" for k, v in overrides.items()]
    path.write_text(existing + "\n".join(lines) + "\n", encoding="utf-8")


def engine_version(binary: Path) -> str | None:
    try:
        out = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32"
                             else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    txt = (out.stdout + out.stderr).strip().splitlines()
    return next((x for x in txt if "version" in x.lower()), txt[0] if txt else None)


def run_first_run(home: Path | None = None, *, pack: Path | None = None, on_step: Step | None = None,
                  verify_hashes: bool = True) -> FirstRunResult:
    from orakion.app import create_app_context
    from orakion.config import load_config
    from orakion.hardware.adaptive import adapt
    from orakion.hardware.detect import detect
    from orakion.setup.modelpack import install_pack, verify_pack

    res = FirstRunResult(done=False)

    def step(name: str, status: str, detail: str) -> None:
        res.steps.append({"step": name, "status": status, "detail": detail})
        if on_step:
            on_step(name, status, detail)

    cfg = load_config(home)
    cfg.ensure_dirs()
    hw = detect(cfg.home)
    step("hardware", "ok", f"{hw.cpu_model} | {hw.cpu_physical_cores} núcleos | RAM {hw.ram_total_gib} GiB "
                           f"({hw.ram_available_gib} disponível) | GPU: "
                           f"{', '.join(g.name for g in hw.gpus) or 'nenhuma'} | disco {hw.storage_kind or 'n/d'}")
    plan = adapt(hw)
    write_engine_config(cfg.home, plan.config_overrides())
    step("parametros", "ok" if plan.level == "ok" else "aviso",
         f"threads={plan.threads}, contexto={plan.ctx_size}, modelos simultâneos={plan.max_resident}"
         + ("; " + " ".join(plan.warnings) if plan.warnings else ""))
    cfg = load_config(home)
    binary = cfg.resolve_llama_server()
    ver = engine_version(binary) if binary else None
    step("motor", "ok" if ver else "falha", f"{ver} ({binary})" if ver else
         "motor llama.cpp não encontrado ou não executa (reinstale a ORAKION AI)")
    ctx = create_app_context(home)
    try:
        pack = pack or find_model_pack(cfg.home)
        if pack is None and not ctx.catalog.ready_models():
            step("modelos", "falha", "nenhum modelo instalado e nenhum pacote de modelos encontrado "
                                     "(coloque a pasta ORAKION-Modelos ao lado do instalador)")
        elif pack is not None:
            checks = verify_pack(pack, quick=not verify_hashes)
            bad = [c for c in checks if not c["ok"]]
            if bad:
                step("integridade", "falha", "; ".join(f"{c['file']}: {c['status']}" for c in bad))
            else:
                step("integridade", "ok", f"{len(checks)} arquivos conferidos ({checks[0]['status']})")
                res.models = install_pack(ctx, pack, copy=False)
                step("modelos", "ok", "; ".join(f"{m['name']} [{m['status']}]" for m in res.models))
        else:
            step("modelos", "ok", f"{len(ctx.catalog.ready_models())} modelo(s) já instalados")
        plan = adapt(hw, ctx.catalog.ready_models())
        res.plan = plan.to_dict()
        fits = [f for f in plan.models if f.feasible]
        step("adequacao", "ok" if fits else "aviso",
             "; ".join(f"{f.name}: {'cabe' if f.feasible else 'não cabe'}"
                       + (" (memória ajustada)" if f.memory_mode != "resident" else "") for f in plan.models)
             or "sem modelos para avaliar")
        from orakion.health.check import run_checks

        rep = run_checks(ctx)
        step("diagnostico", {"ok": "ok", "warn": "aviso"}.get(rep["status"], "falha"),
             "; ".join(f"{c['name']}={c['status']}" for c in rep["checks"]))
    finally:
        ctx.close()
    res.done = not any(s["status"] == "falha" for s in res.steps)
    if res.done:
        state_path(cfg.home).write_text(json.dumps(res.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return res
