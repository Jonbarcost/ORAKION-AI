"""Diagnóstico automatizado para o proprietário executar após a instalação (`orakion diagnose`).

Reúne: inventário de hardware, plano adaptativo, saúde (banco, auditoria, motor, modelo, disco, memória, política
offline), integridade dos modelos e — com `engine=True` — uma prova real: carrega o modelo que o roteador escolhe,
gera uma resposta curta, mede carregamento, primeira resposta, tokens/s, pico de memória do motor e o tempo de
cancelamento. Também tenta uma conexão externa para provar que a política offline a bloqueia.

Grava JSON e Markdown em ORAKION_HOME/logs/diagnostics/. Não envia nada para fora.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import psutil

from orakion import __version__
from orakion.util import utc_now

PROMPT = "Em uma frase: o que é um backup 3-2-1?"


def _peak_rss_watch(stop: threading.Event, out: dict) -> None:
    peak = 0
    while not stop.is_set():
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                if "llama-server" in (p.info["name"] or ""):
                    peak = max(peak, p.info["memory_info"].rss)
            except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
                continue
        out["peak_rss_gib"] = round(peak / 1024**3, 2)
        stop.wait(0.5)


def offline_probe() -> dict:
    """Tenta conectar a um endereço externo (porta 443). Com a política ativa, deve ser bloqueado localmente."""
    from orakion.errors import OrakionError

    t0 = time.perf_counter()
    try:
        s = socket.create_connection(("1.1.1.1", 443), timeout=3)
        s.close()
        return {"blocked": False, "detail": "conexão externa ESTABELECIDA: a política offline não está ativa"}
    except OrakionError as e:
        return {"blocked": True, "detail": f"bloqueada pelo Guardian ({e.code}) em {time.perf_counter() - t0:.3f}s"}
    except OSError as e:
        return {"blocked": True, "detail": f"sem rota/sem rede ({type(e).__name__}); política: verificar guarda"}


def engine_probe(ctx, mode: str = "equilibrado") -> dict:
    from orakion.inference.base import CancelToken

    out: dict = {"prompt": PROMPT}
    stop = threading.Event()
    th = threading.Thread(target=_peak_rss_watch, args=(stop, out), daemon=True)
    th.start()
    t0 = time.perf_counter()
    first = None
    text = []
    done = None
    try:
        for ev in ctx.chat.chat(PROMPT, mode=mode, use_memory=False, use_knowledge=False, seed=1234):
            if ev["type"] == "route":
                out["model"], out["route"], out["governance"] = ev["model"], ev["reason"], ev.get("governance")
            elif ev["type"] == "delta":
                first = first or time.perf_counter() - t0
                text.append(ev["text"])
            elif ev["type"] == "done":
                done = ev
        out.update({"status": done["status"] if done else "sem resposta", "answer": "".join(text)[:400],
                    "first_token_s": round(first, 2) if first else None,
                    "total_s": round(time.perf_counter() - t0, 2),
                    "tokens_per_s": (done or {}).get("metrics", {}).get("tokens_per_s"),
                    "load_note": "inclui o carregamento do modelo (primeira geração)"})
        # cancelamento: inicia uma geração longa e cancela após o primeiro trecho
        tok = CancelToken()
        t1 = None
        for ev in ctx.chat.chat("Liste 40 boas práticas de segurança, uma por linha.", mode=mode, cancel=tok,
                                use_memory=False, use_knowledge=False):
            if ev["type"] == "delta" and t1 is None:
                t1 = time.perf_counter()
                tok.cancel("user")
            elif ev["type"] == "done":
                out["cancel_status"] = ev["status"]
        out["cancel_s"] = round(time.perf_counter() - t1, 2) if t1 else None
    except Exception as e:  # noqa: BLE001 - o diagnóstico registra a falha em vez de abortar
        out["status"] = "falha"
        out["error"] = f"{type(e).__name__}: {getattr(e, 'message', str(e))}"
    finally:
        stop.set()
        th.join(timeout=2)
    return out


def run_diagnosis(ctx, *, engine: bool = False, deep: bool = False, disk: bool = True) -> dict:
    from orakion.guardian.network import offline_status
    from orakion.hardware.adaptive import adapt
    from orakion.hardware.detect import detect
    from orakion.health.check import run_checks
    from orakion.health.disk import check as disk_check

    hw = detect(ctx.config.home)
    plan = adapt(hw, ctx.catalog.ready_models())
    rep = {"at": utc_now(), "version": __version__, "hardware": hw.to_dict(), "plan": plan.to_dict(),
           "health": run_checks(ctx, deep=deep), "offline": offline_status(), "offline_probe": offline_probe(),
           "models": [{"id": m.id, "name": m.name, "status": ctx.catalog.product_status(m),
                       "size_gib": round(m.size_bytes / 1024**3, 2)} for m in ctx.catalog.ready_models()]}
    if disk:
        rep["disk_health"] = disk_check()
    if deep:
        rep["integrity"] = [ctx.catalog.verify(m["id"]) for m in rep["models"]]
    if engine:
        rep["engine_probe"] = engine_probe(ctx)
    fails = [c for c in rep["health"]["checks"] if c["status"] == "fail"]
    if not rep["offline_probe"]["blocked"]:
        fails.append({"name": "offline_probe"})
    if engine and rep["engine_probe"].get("status") != "succeeded":
        fails.append({"name": "engine_probe"})
    if deep and not all(i["ok"] for i in rep["integrity"]):
        fails.append({"name": "integrity"})
    disk_status = rep.get("disk_health", {}).get("status", "ok")
    if disk_status == "fail":
        fails.append({"name": "disk_health"})
    rep["status"] = "fail" if fails or plan.level == "insuficiente" else (
        "warn" if plan.warnings or rep["health"]["status"] == "warn" or disk_status == "warn" else "ok")
    return rep


def _gpus(hw: dict) -> str:
    items = []
    for g in hw["gpus"]:
        vram = g["vram_total_gib"]
        items.append(g["name"] + (f" ({vram} GiB)" if vram else ""))
    return ", ".join(items) or "nenhuma"


def to_markdown(rep: dict) -> str:
    hw, plan = rep["hardware"], rep["plan"]
    lines = [f"# Diagnóstico ORAKION AI {rep['version']} — {rep['at']}", "",
             f"**Resultado geral: {rep['status'].upper()}**", "", "## Computador",
             f"- Sistema: {hw['os']} {hw['os_version']} ({hw['arch']})",
             f"- Processador: {hw['cpu_model']} — {hw['cpu_physical_cores']} núcleos físicos, "
             f"{hw['cpu_logical_cores']} lógicos; instruções: {', '.join(hw['cpu_flags']) or 'não verificado'}",
             f"- Memória: {hw['ram_total_gib']} GiB (disponível agora: {hw['ram_available_gib']} GiB)",
             f"- GPU: {_gpus(hw)}",
             f"- Disco: {hw['disk_free_gib']} GiB livres ({hw['storage_kind'] or 'tipo não verificado'})", "",
             "## Ajuste automático",
             f"- Threads: {plan['threads']} | contexto: {plan['ctx_size']} | modelos carregados ao mesmo tempo: "
             f"{plan['max_resident']}"]
    lines += [f"- Aviso: {w}" for w in plan["warnings"]]
    for f in plan["models"]:
        lines.append(f"- {f['name']}: {'cabe' if f['feasible'] else 'NÃO cabe'} ({f['device']}, contexto "
                     f"{f['ctx_size']}, ~{f['est_ram_gib']} GiB{', memória ajustada' if f['memory_mode'] != 'resident' else ''})")  # noqa: E501
    lines += ["", "## Saúde"] + [f"- [{c['status'].upper()}] {c['name']}: {c['detail']}"
                                  for c in rep["health"]["checks"]]
    lines += [f"- Conexão externa de teste: {'BLOQUEADA' if rep['offline_probe']['blocked'] else 'PERMITIDA'} — "
              f"{rep['offline_probe']['detail']}"]
    if "disk_health" in rep:
        from orakion.health.disk import to_markdown as disk_md

        lines += [""] + disk_md(rep["disk_health"])
    lines += ["", "## Modelos"] + [f"- {m['name']} — {m['status']} ({m['size_gib']} GiB)" for m in rep["models"]]
    for i in rep.get("integrity", []):
        lines.append(f"- SHA-256 {i['id']}: {'confere' if i['ok'] else 'DIVERGE'}")
    if "engine_probe" in rep:
        e = rep["engine_probe"]
        lines += ["", "## Teste real do motor", f"- Modelo: {e.get('model')} ({e.get('governance')})",
                  f"- Resultado: {e.get('status')} {e.get('error') or ''}",
                  f"- Primeira resposta (com carregamento): {e.get('first_token_s')} s; total {e.get('total_s')} s",
                  f"- Velocidade: {e.get('tokens_per_s')} tokens/s; pico de memória do motor: "
                  f"{e.get('peak_rss_gib')} GiB",
                  f"- Cancelamento: {e.get('cancel_status')} em {e.get('cancel_s')} s",
                  f"- Resposta: {e.get('answer')}"]
    lines += ["", "Este relatório fica só neste computador. Envie-o à engenharia apenas se quiser."]
    return "\n".join(lines) + "\n"


def save(rep: dict, logs_dir: Path) -> tuple[Path, Path]:
    d = logs_dir / "diagnostics"
    d.mkdir(parents=True, exist_ok=True)
    stamp = rep["at"].replace(":", "").replace("-", "")[:15]
    j, m = d / f"diagnostico-{stamp}.json", d / f"diagnostico-{stamp}.md"
    j.write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    m.write_text(to_markdown(rep), encoding="utf-8")
    return j, m
