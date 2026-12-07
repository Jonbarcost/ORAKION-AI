"""ORAKION LAB — executa um conjunto de cenários com gabarito objetivo (regex) no motor real.

Registra parâmetros, modelo, hardware, sementes e resultados brutos. Não altera critérios após execução:
mudanças de critério exigem nova versão do arquivo de cenários.
Uso: python scripts/lab_run.py laboratory/scenarios/smoke-v0.jsonl [saida.json] [--seed N]
"""

import argparse
import json
import re
import sys
from pathlib import Path

from orakion.app import create_app_context
from orakion.hardware.detect import detect
from orakion.util import sha256_file, utc_now

ap = argparse.ArgumentParser()
ap.add_argument("scenarios")
ap.add_argument("output", nargs="?")
ap.add_argument("--seed", type=int, default=1234)
args = ap.parse_args()

path = Path(args.scenarios)
cases = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
ctx = create_app_context()
model = ctx.catalog.selected()
hw = detect()
results = []
for c in cases:
    evs = list(ctx.chat.chat(c["prompt"], mode=c["mode"], seed=args.seed))  # sessão nova por cenário
    text = "".join(e["text"] for e in evs if e["type"] == "delta")
    final = evs[-1]
    ok_match = all(re.search(p, text) for p in c["must_match"])
    ok_not = not any(re.search(p, text, re.M) for p in c["must_not_match"])
    passed = final.get("status") == "succeeded" and ok_match and ok_not
    results.append({"id": c["id"], "category": c["category"], "passed": passed, "status": final.get("status"),
                    "output": text, "metrics": final.get("metrics")})
    print(f"{'PASS' if passed else 'FAIL'} {c['id']:<11} {text[:90]!r}", flush=True)
ctx.close()
by_cat = {}
for r in results:
    d = by_cat.setdefault(r["category"], [0, 0])
    d[0] += r["passed"]
    d[1] += 1
report = {"run_at": utc_now(), "scenario_file": str(path), "scenario_sha256": sha256_file(path),
          "seed": args.seed, "model": {"name": model.name, "sha256": model.sha256, "quantization": model.quantization},
          "engine": ctx.engine.version(), "hardware": {"cpu": hw.cpu_model, "cores": hw.cpu_physical_cores,
                                                       "ram_gib": hw.ram_total_gib, "gpus": [g.name for g in hw.gpus]},
          "passed": sum(r["passed"] for r in results), "total": len(results),
          "by_category": {k: f"{v[0]}/{v[1]}" for k, v in by_cat.items()}, "results": results}
print(f"TOTAL {report['passed']}/{report['total']} {report['by_category']}")
if args.output:
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
sys.exit(0)
