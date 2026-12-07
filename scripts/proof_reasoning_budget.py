"""Prova real do orçamento de raciocínio (ADR-0012): Qwen3.5-9B com raciocínio forçado no prompt rec-003.

Uso: ORAKION_LLAMA_SERVER=... ORAKION_MODEL_PACK=<pacote> \\
       python scripts/proof_reasoning_budget.py <home> [modo] [saida.json]
"""
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

home = Path(sys.argv[1])
home.mkdir(parents=True, exist_ok=True)
(home / "config.toml").write_text('routing_mode = "manual"\n')
os.environ["ORAKION_HOME"] = str(home)
import orakion.core.orchestrator as orch
from orakion.app import create_app_context
from orakion.setup.modelpack import install_pack

ctx = create_app_context(home)
if not ctx.catalog.ready_models():
    install_pack(ctx, Path(os.environ.get("ORAKION_MODEL_PACK", "ORAKION-Modelos")), copy=False)
m = next(x for x in ctx.catalog.ready_models() if "3.5" in x.name)
ctx.catalog.select(m.id)
_orig = orch.classify
orch.classify = lambda *a, **k: dataclasses.replace(_orig(*a, **k), needs_thinking=True)
prompt = "Um disco de RAID 5 falhou. O que NÃO fazer antes de trocar o disco e reconstruir? Cite dois cuidados."
t0 = time.time()
evs = []
text = []
mode = sys.argv[2] if len(sys.argv) > 2 else "equilibrado"
for ev in ctx.chat.chat(prompt, mode=mode, use_memory=False, use_knowledge=False, seed=1234):
    if ev["type"] == "delta":
        text.append(ev["text"])
    else:
        evs.append(ev)
        if ev["type"] != "reasoning":
            print(f"[{time.time()-t0:7.1f}s]", json.dumps(ev, ensure_ascii=False)[:600], flush=True)
        elif ev["chars"] % 4000 < 400:
            print(f"[{time.time()-t0:7.1f}s] raciocínio {ev['tokens']}/{ev['budget']} tokens", flush=True)
print("RESPOSTA:\n" + "".join(text))
out = {"prompt": prompt, "model": m.name, "answer": "".join(text),
       "events": [e for e in evs if e["type"] != "reasoning"], "wall_s": round(time.time() - t0, 1)}
dest = Path(sys.argv[3] if len(sys.argv) > 3 else "prova-raciocinio.json")
dest.write_text(json.dumps(out, ensure_ascii=False, indent=2))
ctx.close()
