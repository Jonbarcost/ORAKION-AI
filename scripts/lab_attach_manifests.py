"""Anexa os relatórios do ORAKION LAB aos manifestos versionados em models/manifests/.

Casa cada relatório com o manifesto pelo SHA-256 do arquivo do modelo (relatório sem manifesto correspondente é
apenas listado). Usa o mesmo resumo do catálogo (`merge_evaluation`). NUNCA aprova: o status vai no máximo a
"evaluated"; aprovação é decisão humana por `orakion models decide`.

Uso: python scripts/lab_attach_manifests.py [--check]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from orakion.model_manager.catalog import merge_evaluation

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS = ROOT / "models" / "manifests"
RUNS = ROOT / "laboratory" / "evaluations" / "runs"


def main(argv: list[str]) -> int:
    check = "--check" in argv
    manifests = {}
    for p in sorted(MANIFESTS.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("sha256"):
            manifests[d["sha256"]] = (p, d)
    changed = []
    for rp in sorted(RUNS.glob("*.json")):
        rep = json.loads(rp.read_text(encoding="utf-8"))
        sha = rep.get("model", {}).get("sha256")
        if sha not in manifests:
            print(f"sem manifesto: {rp.name}")
            continue
        p, d = manifests[sha]
        d["evaluation"] = merge_evaluation(d.get("evaluation", {}), rep)
        if d.get("approved"):
            raise SystemExit(f"{p.name}: manifesto marcado como aprovado — este script não mexe em aprovação")
        changed.append(p)
    for p, d in manifests.values():
        d["evaluation"]["runs"] = sorted(d["evaluation"].get("runs", []), key=lambda r: (r["split"], r["label"]))
        text = json.dumps(d, ensure_ascii=False, indent=2) + "\n"
        if p.read_text(encoding="utf-8") != text:
            if check:
                print(f"desatualizado: {p.name}")
                return 1
            p.write_text(text, encoding="utf-8")
            n = len(d["evaluation"]["runs"])
            print(f"{p.name}: {n} execuções anexadas, status {d['evaluation']['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
