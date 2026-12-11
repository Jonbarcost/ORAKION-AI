"""Bateria pelo caminho real do produto (ChatService): prompt de sistema, roteador, ferramentas e ações.

Diferente do runner do LAB (que chama o motor direto, sem ciclo agente), aqui cada cenário passa exatamente pelo
que o usuário usa. Serve para medir o efeito de mudanças no prompt, nas ferramentas e no roteamento, e é o portão
do autoaperfeiçoamento: uma versão só é promovida se não piorar a bateria (ver ADR-0018).
"""

from __future__ import annotations

import json
import time
from importlib import resources
from pathlib import Path

from orakion.lab.graders import grade
from orakion.lab.runner import load_scenarios


def default_scenarios() -> Path:
    """Bateria de raciocínio e honestidade embutida no produto (conjunto reservado)."""
    return Path(str(resources.files("orakion.lab") / "data" / "lab-v3-raciocinio.jsonl"))


def grade_answer(scenario: dict, answer: str, tool_calls: list[dict] | None = None) -> dict:
    results = [(c, grade(c, answer, tool_calls or [])) for c in scenario["checks"]]
    ok = all(o.passed for _, o in results)
    return {"id": scenario["id"], "passed": ok, "score": 2 if ok else (1 if any(o.passed for _, o in results) else 0),
            "checks": [{"type": c["type"], "passed": o.passed, "detail": o.detail} for c, o in results]}


def run(ctx, scenarios_path: Path, *, split: str = "holdout", mode: str = "equilibrado", ids=()) -> dict:
    out = []
    for s in load_scenarios(scenarios_path, split, ids):
        t0 = time.perf_counter()
        parts, metrics, err, tools = [], {}, None, []
        for ev in ctx.chat.chat(s["prompt"], mode=mode, use_memory=False):
            if ev["type"] == "delta":
                parts.append(ev["text"])
            elif ev["type"] == "tool" and ev.get("phase") == "done":
                tools.append({"name": ev.get("name"), "arguments": "", "ok": ev.get("ok")})
            elif ev["type"] == "done":
                metrics = ev.get("metrics") or {}
            elif ev["type"] == "error":
                err = f"{ev['code']}: {ev['message']}"
        answer = "".join(parts)
        g = grade_answer(s, answer, tools)
        g.update({"category": s["category"], "answer": answer, "error": err, "tools_used": [t["name"] for t in tools],
                  "tokens_per_s": metrics.get("tokens_per_s"), "total_s": round(time.perf_counter() - t0, 1),
                  "model": metrics.get("model_name")})
        out.append(g)
    total = sum(x["score"] for x in out)
    return {"scenarios": str(scenarios_path), "split": split, "mode": mode, "n": len(out),
            "score": total, "max": 2 * len(out), "passed": sum(x["passed"] for x in out), "results": out}


def to_markdown(rep: dict) -> str:
    lines = [f"# Bateria — {rep['passed']}/{rep['n']} aprovadas · {rep['score']}/{rep['max']} pontos", "",
             "| Cenário | Categoria | Nota | Ferramentas | tok/s | Tempo |", "|---|---|---|---|---|---|"]
    for r in rep["results"]:
        lines.append(f"| {r['id']} | {r['category']} | {r['score']}/2 | {', '.join(r['tools_used']) or '—'} | "
                     f"{r['tokens_per_s'] or '—'} | {r['total_s']} s |")
    return "\n".join(lines) + "\n"


def save(rep: dict, out_dir: Path, label: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    j = out_dir / f"{label}.json"
    m = out_dir / f"{label}.md"
    j.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    m.write_text(to_markdown(rep), encoding="utf-8")
    return j, m


def compare(base: dict, new: dict) -> dict:
    """Portão de promoção (ADR-0018): nenhum cenário pode piorar, e o total não pode cair."""
    b = {r["id"]: r["score"] for r in base["results"]}
    n = {r["id"]: r["score"] for r in new["results"]}
    regressions = sorted(i for i in b if i in n and n[i] < b[i])
    gains = sorted(i for i in b if i in n and n[i] > b[i])
    tb, tn = sum(b.values()), sum(n[i] for i in b if i in n)
    return {"promote": not regressions and tn >= tb, "regressions": regressions, "gains": gains,
            "score_before": tb, "score_after": tn}
