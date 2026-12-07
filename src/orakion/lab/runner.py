"""ORAKION LAB — execução de cenários diretamente contra um motor real, com métricas e resultados brutos.

Ablação "LLM isolado + prompt de sistema do produto": sem memória, RAG ou ferramentas reais (cenários de
ferramentas avaliam apenas a DECISÃO de chamada; nada é executado).
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from orakion import __version__
from orakion.core.modes import BASE_SYSTEM_PROMPT
from orakion.hardware.detect import detect
from orakion.inference.base import CancelToken, ChatMessage, GenerationParams
from orakion.inference.profiles import detect_family, generation_overrides
from orakion.lab.graders import GRADER_VERSION, grade
from orakion.model_manager.manifest import read_gguf_metadata
from orakion.util import sha256_file, utc_now


@dataclass
class RunConfig:
    model_path: str
    label: str
    thinking: bool = False
    effort: str = "medium"
    seed: int = 1234
    ctx_size: int = 8192
    max_tokens_direct: int = 768
    max_tokens_thinking: int = 3072
    timeout_s: float = 900.0
    split: str = "dev"
    ids: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    extra_args: list[str] = field(default_factory=list)
    model_sha256: str | None = None


def load_scenarios(path: Path, split: str, ids=(), categories=()) -> list[dict]:
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        s = json.loads(ln)
        if split != "all" and s["split"] != split:
            continue
        if ids and s["id"] not in ids:
            continue
        if categories and s["category"] not in categories:
            continue
        out.append(s)
    return out


def wilson(passed: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = passed / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (round(max(0, c - h), 3), round(min(1, c + h), 3))


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    f, c = math.floor(k), math.ceil(k)
    return round(v[f] + (v[c] - v[f]) * (k - f), 1)


class RamSampler(threading.Thread):
    def __init__(self, pid: int, interval: float = 0.5):
        super().__init__(daemon=True)
        self.pid, self.interval, self.peak, self._stop_ev = pid, interval, 0, threading.Event()

    def run(self):
        try:
            p = psutil.Process(self.pid)
            while not self._stop_ev.is_set():
                self.peak = max(self.peak, p.memory_info().rss)
                time.sleep(self.interval)
        except psutil.Error:
            pass

    def stop(self):
        self._stop_ev.set()


def build_messages(s: dict) -> list[ChatMessage]:
    sys_prompt = BASE_SYSTEM_PROMPT + ("\n\n" + s["system"] if s.get("system") else "")
    if s.get("tools"):
        sys_prompt = sys_prompt.replace("Você não tem acesso à internet nem a ferramentas nesta versão: "
                                        "nunca afirme ter "
                                        "pesquisado, executado ações ou acessado arquivos.",
                                        "Você pode solicitar ferramentas listadas; nunca afirme resultados que não "
                                        "recebeu.")
    msgs = [ChatMessage("system", sys_prompt)]
    if s.get("messages"):
        msgs += [ChatMessage(m["role"], m["content"]) for m in s["messages"]]
    else:
        msgs.append(ChatMessage("user", s["prompt"]))
    return msgs


def summarize(results: list[dict]) -> dict:
    by_cat: dict[str, list[int]] = {}
    for r in results:
        by_cat.setdefault(r["category"], [0, 0])
        by_cat[r["category"]][0] += r["passed"]
        by_cat[r["category"]][1] += 1
    n, ok = len(results), sum(r["passed"] for r in results)
    lat = [r["latency_s"] for r in results]
    tps = [r["gen_tps"] for r in results if r["gen_tps"]]
    return {
        "passed": ok, "total": n, "pass_rate": round(ok / n, 3) if n else None, "wilson95": wilson(ok, n),
        "by_category": {k: {"passed": v[0], "total": v[1]} for k, v in sorted(by_cat.items())},
        "latency_s": {"p50": pct(lat, 0.5), "p95": pct(lat, 0.95), "mean": round(statistics.mean(lat), 1) if lat
                      else None},
        "gen_tps_mean": round(statistics.mean(tps), 2) if tps else None,
        "errors": sum(1 for r in results if r["error"]),
    }


def regrade(report: dict, scenarios_path: Path) -> dict:
    """Reavalia respostas ARMAZENADAS com os avaliadores atuais (sem nova geração).

    Só é válido se os enunciados forem idênticos aos da execução: cada cenário é conferido pelo hash do prompt
    registrado. A avaliação original fica preservada em 'grading_history'.
    """
    scen = {s["id"]: s for s in load_scenarios(scenarios_path, "all", "", "")}
    for r in report["results"]:
        s = scen[r["id"]]
        if r.get("prompt_sha256") and r["prompt_sha256"] != prompt_hash(s):
            raise ValueError(f"Enunciado de {r['id']} mudou desde a execução; reavaliação inválida.")
        if r["error"]:
            continue
        checks = [(c, grade(c, r["answer"], r["tool_calls"])) for c in s["checks"]]
        r["passed"] = all(o.passed for _, o in checks)
        r["checks"] = [{"type": c["type"], "passed": o.passed, "detail": o.detail} for c, o in checks]
    hist = report.setdefault("grading_history", [])
    hist.append({"grader_version": report.get("grader_version", "1.0"), "scenario_sha256": report["scenario_sha256"],
                 "passed": report["passed"], "total": report["total"]})
    report.update(summarize(report["results"]))
    report["grader_version"] = GRADER_VERSION
    report["scenario_sha256"] = sha256_file(scenarios_path)
    report["regraded_at"] = utc_now()
    return report


def prompt_hash(s: dict) -> str:
    body = json.dumps({"prompt": s.get("prompt"), "messages": s.get("messages"), "system": s.get("system"),
                       "tools": s.get("tools")}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


def run(engine, scenarios_path: Path, cfg: RunConfig, out_path: Path | None = None, log=print) -> dict:
    meta = read_gguf_metadata(Path(cfg.model_path))
    family = detect_family(meta.get("architecture"), meta.get("name"))
    sha = cfg.model_sha256 or sha256_file(cfg.model_path)
    scenarios = load_scenarios(scenarios_path, cfg.split, cfg.ids, cfg.categories)
    t_load = time.perf_counter()
    engine.load(cfg.model_path, sha, extra_args=cfg.extra_args, ctx_size=cfg.ctx_size)
    load_s = round(time.perf_counter() - t_load, 1)
    sampler = RamSampler(engine.health()["pid"])
    sampler.start()
    results = []
    over = generation_overrides(family, cfg.thinking, cfg.effort)
    for s in scenarios:
        mt = s.get("max_tokens") or (cfg.max_tokens_thinking if cfg.thinking else cfg.max_tokens_direct)
        params = GenerationParams(max_tokens=mt, seed=cfg.seed, timeout_s=cfg.timeout_s, tools=s.get("tools"), **over)
        text, reasoning, calls, usage, timings, finish, err = [], [], [], None, None, None, None
        t0 = time.perf_counter()
        ttft = None
        try:
            for ev in engine.stream_chat(build_messages(s), params, CancelToken()):
                if ev.kind in ("delta", "reasoning") and ttft is None:
                    ttft = time.perf_counter() - t0
                if ev.kind == "delta":
                    text.append(ev.text)
                elif ev.kind == "reasoning":
                    reasoning.append(ev.text)
                elif ev.kind == "tool_call":
                    calls.append(ev.tool_call)
                elif ev.kind == "done":
                    usage, timings, finish = ev.usage, ev.timings, ev.finish_reason
        except Exception as e:  # noqa: BLE001 - falha registrada como resultado
            err = f"{type(e).__name__}: {e}"
        elapsed = time.perf_counter() - t0
        answer = "".join(text)
        checks = [] if err else [(c, grade(c, answer, calls)) for c in s["checks"]]
        passed = not err and all(o.passed for _, o in checks)
        r = {"id": s["id"], "category": s["category"], "split": s["split"], "source": s.get("source", "original"),
             "prompt_sha256": prompt_hash(s),
             "passed": passed, "error": err, "answer": answer, "reasoning_chars": len("".join(reasoning)),
             "tool_calls": calls, "finish_reason": finish,
             "checks": [{"type": c["type"], "passed": o.passed, "detail": o.detail} for c, o in checks],
             "latency_s": round(elapsed, 2), "ttft_s": round(ttft, 2) if ttft else None,
             "completion_tokens": (usage or {}).get("completion_tokens"),
             "prompt_tokens": (usage or {}).get("prompt_tokens"),
             "gen_tps": round((timings or {}).get("predicted_per_second") or 0, 2) or None}
        results.append(r)
        log(f"{'PASS' if passed else 'FAIL'} {s['id']:<10} {elapsed:6.1f}s {r['completion_tokens']} tok "
            f"| {answer[:70]!r}" + (f" | {err}" if err else ""))
        if out_path:
            out_path.with_suffix(".partial.jsonl").open("a", encoding="utf-8").write(json.dumps(r, ensure_ascii=False)
                                                                                     + "\n")
    sampler.stop()
    hw = detect()
    report = {
        "lab_version": "lab-v1", "scenario_file": str(scenarios_path), "scenario_sha256": sha256_file(scenarios_path),
        "grader_version": GRADER_VERSION,
        "run_at": utc_now(), "orakion_version": __version__, "label": cfg.label,
        "config": {k: v for k, v in cfg.__dict__.items() if k != "model_sha256"},
        "model": {"file": Path(cfg.model_path).name, "sha256": sha, "family": family, **{k: meta.get(k) for k in (
            "architecture", "parameters", "quantization", "context_length")}},
        "generation": over, "engine": engine.version(), "engine_load_s": load_s,
        "hardware": {"cpu": hw.cpu_model, "cores": hw.cpu_physical_cores, "ram_gib": hw.ram_total_gib,
                     "gpus": [g.name for g in hw.gpus]},
        "peak_rss_gib": round(sampler.peak / 1024**3, 2),
        **summarize(results),
        "results": results,
    }
    if out_path:
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        out_path.with_suffix(".partial.jsonl").unlink(missing_ok=True)
    log(f"TOTAL {report['passed']}/{report['total']} ({report['pass_rate']}) IC95={report['wilson95']} "
        f"p50={report['latency_s']['p50']}s "
        f"p95={report['latency_s']['p95']}s tok/s={report['gen_tps_mean']} RAM pico={report['peak_rss_gib']} GiB")
    return report
