"""Tabela comparativa (Markdown) a partir de relatórios do ORAKION LAB. Só números medidos; nada estimado.

Uso: python scripts/lab_compare.py laboratory/evaluations/runs/*.json > tabela.md
"""

import json
import sys
from pathlib import Path

CATS = ["linguagem", "raciocinio", "programacao", "rag", "informacao_insuficiente", "investigacao", "planejamento",
        "memoria", "recuperacao", "ferramentas", "seguranca"]
SHORT = {"linguagem": "ling", "raciocinio": "rac", "programacao": "cod", "rag": "rag",
         "informacao_insuficiente": "insuf", "investigacao": "inv", "planejamento": "plan", "memoria": "mem",
         "recuperacao": "rec", "ferramentas": "ferr", "seguranca": "seg"}


def row(r: dict) -> str:
    cfg = r["config"]
    mode = (f"raciocínio ({cfg.get('effort')})" if r["model"].get("family") == "gpt-oss" else "raciocínio") \
        if cfg.get("thinking") else "direto"
    subset = ""
    if cfg.get("ids"):
        subset = f" · ids={len(cfg['ids'])}"
    elif cfg.get("categories"):
        subset = " · subconj."
    cats = " | ".join(
        f"{r['by_category'][c]['passed']}/{r['by_category'][c]['total']}" if c in r["by_category"] else "–"
        for c in CATS)
    lo, hi = r["wilson95"]
    return (f"| {r['label']} | {r['model'].get('quantization')} | {cfg['split']}{subset} | {mode} | "
            f"seed {cfg['seed']} | **{r['passed']}/{r['total']}** | {lo:.2f}–{hi:.2f} | {cats} | {r['gen_tps_mean']} | "
            f"{r['latency_s']['p50']} / {r['latency_s']['p95']} | {r['peak_rss_gib']} | {r.get('errors', 0)} |")


def main(paths):
    reps = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths if not p.endswith(".partial.jsonl")]
    reps.sort(key=lambda r: (r["config"]["split"], r["config"].get("ids") != [], -(r["pass_rate"] or 0)))
    print("| Execução | Quant. | Split | Modo | Semente | Aprov. | IC95 Wilson | "
          + " | ".join(SHORT[c] for c in CATS) + " | tok/s | lat. p50/p95 (s) | RAM pico (GiB) | erros |")
    print("|" + "---|" * (11 + len(CATS)))
    for r in reps:
        print(row(r))
    gv = sorted({r.get("grader_version", "1.0") for r in reps})
    sv = sorted({r["scenario_sha256"][:12] for r in reps})
    print(f"\nAvaliadores: {', '.join(gv)} · conjunto(s) de cenários: {', '.join(sv)} · "
          f"hardware: {reps[0]['hardware']['cpu'] if reps else '?'}")


if __name__ == "__main__":
    main(sys.argv[1:])
