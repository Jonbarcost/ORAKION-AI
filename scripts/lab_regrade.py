"""Reavalia relatórios do ORAKION LAB com os avaliadores atuais, sem gerar novas respostas.

Uso: python scripts/lab_regrade.py laboratory/evaluations/runs/*.json
Recusa se algum enunciado tiver mudado desde a execução (hash do prompt por cenário, quando registrado).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from orakion.lab.runner import regrade  # noqa: E402

for p in map(Path, sys.argv[1:]):
    rep = json.loads(p.read_text(encoding="utf-8"))
    scen = Path(rep.get("scenario_file") or ROOT / "laboratory/scenarios/lab-v1.jsonl")
    before = (rep["passed"], rep["total"])
    regrade(rep, scen)
    p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{p.name}: {before[0]}/{before[1]} → {rep['passed']}/{rep['total']} (avaliadores {rep['grader_version']})")
