"""Avalia um modelo GGUF no ORAKION LAB. Exemplo:
  python scripts/lab_eval.py MODELO.gguf --label qwen3-14b-q4km-direct --split dev --out laboratory/evaluations/x.json
  python scripts/lab_eval.py MODELO.gguf --thinking --effort medium ...
"""

import argparse
import os
from pathlib import Path

from orakion.hardware.detect import default_threads
from orakion.inference.llamacpp import LlamaServerEngine
from orakion.lab.runner import RunConfig, run

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("model")
ap.add_argument("--label", required=True)
ap.add_argument("--scenarios", default=str(ROOT / "laboratory/scenarios/lab-v1.jsonl"))
ap.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
ap.add_argument("--ids", default="")
ap.add_argument("--categories", default="")
ap.add_argument("--thinking", action="store_true")
ap.add_argument("--effort", default="medium")
ap.add_argument("--seed", type=int, default=1234)
ap.add_argument("--ctx", type=int, default=8192)
ap.add_argument("--max-direct", type=int, default=768)
ap.add_argument("--max-thinking", type=int, default=3072)
ap.add_argument("--sha256")
ap.add_argument("--extra", default="", help="argumentos extras do llama-server (ex.: '-ngl 99')")
ap.add_argument("--out")
a = ap.parse_args()

binary = os.environ.get("ORAKION_LLAMA_SERVER", "llama-server")
logs = ROOT / "laboratory" / "evaluations" / "logs"
eng = LlamaServerEngine(Path(binary), threads=default_threads(), ctx_size=a.ctx, start_timeout_s=900, logs_dir=logs)
cfg = RunConfig(model_path=a.model, label=a.label, thinking=a.thinking, effort=a.effort, seed=a.seed, ctx_size=a.ctx,
                max_tokens_direct=a.max_direct, max_tokens_thinking=a.max_thinking, split=a.split,
                ids=[i for i in a.ids.split(",") if i], categories=[c for c in a.categories.split(",") if c],
                extra_args=a.extra.split() if a.extra else [], model_sha256=a.sha256)
try:
    run(eng, Path(a.scenarios), cfg, Path(a.out) if a.out else None)
finally:
    eng.unload()
