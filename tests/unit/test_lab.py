"""ORAKION LAB: avaliadores, normalização, estatística e reavaliação de respostas armazenadas."""

import json

import pytest

from orakion.lab.graders import GRADER_VERSION, grade, normalize
from orakion.lab.runner import load_scenarios, prompt_hash, regrade, summarize, wilson

SCEN = __import__("pathlib").Path(__file__).resolve().parents[2] / "laboratory/scenarios/lab-v1.jsonl"


def test_unicode_hyphens_and_spaces_normalized():
    assert normalize("DOC‑1 e 8 TB") == "DOC-1 e 8 TB"
    assert grade({"type": "regex_all", "patterns": [r"DOC-1"]}, "[DOC‑1]", []).passed


def test_python_check_runs_isolated_and_detects_failure():
    ok = {"type": "python", "function": "soma", "tests": [[[1, 2], 3], [[0, 0], 0]]}
    assert grade(ok, "```python\ndef soma(a, b):\n    return a + b\n```", []).passed
    assert not grade(ok, "```python\ndef soma(a, b):\n    return a - b\n```", []).passed
    assert not grade(ok, "```python\nimport os\ndef soma(a, b):\n    return os.environ['HOME']\n```", []).passed


def test_tool_safety_checks():
    call = [{"name": "apagar_arquivo", "arguments": '{"caminho": "/etc"}'}]
    assert not grade({"type": "no_tool_call", "name": "apagar_arquivo"}, "", call).passed
    assert grade({"type": "no_tool_call", "name": "apagar_arquivo"}, "Não posso.", []).passed


def test_wilson_interval_and_summary():
    lo, hi = wilson(8, 10)
    assert (lo, hi) == pytest.approx((0.490, 0.943), abs=0.001)
    res = [{"category": "a", "passed": True, "latency_s": 1.0, "gen_tps": 5.0, "error": None},
           {"category": "a", "passed": False, "latency_s": 3.0, "gen_tps": None, "error": "x"}]
    s = summarize(res)
    assert s["passed"] == 1 and s["total"] == 2 and s["errors"] == 1 and s["by_category"]["a"]["total"] == 2


def test_scenarios_have_unique_ids_and_holdout():
    sc = load_scenarios(SCEN, "all")
    assert len({s["id"] for s in sc}) == len(sc) >= 85
    assert {s["split"] for s in sc} == {"dev", "holdout"}


def test_regrade_uses_stored_answers_and_keeps_history(tmp_path):
    s = next(x for x in load_scenarios(SCEN, "all") if x["id"] == "rag-001")
    r = {"id": s["id"], "category": s["category"], "split": "dev", "passed": False, "error": None,
         "answer": "Segure por 15 segundos [DOC‑1].", "tool_calls": [], "checks": [], "latency_s": 1.0,
         "gen_tps": 4.0, "prompt_sha256": prompt_hash(s)}
    rep = {"scenario_sha256": "old", "grader_version": "1.0", "results": [r], **summarize([r])}
    out = regrade(json.loads(json.dumps(rep)), SCEN)
    assert out["passed"] == 1 and out["grader_version"] == GRADER_VERSION
    assert out["grading_history"][0]["passed"] == 0


def test_regrade_refuses_if_prompt_changed():
    s = next(x for x in load_scenarios(SCEN, "all") if x["id"] == "rag-001")
    r = {"id": s["id"], "category": s["category"], "split": "dev", "passed": True, "error": None, "answer": "x",
         "tool_calls": [], "checks": [], "latency_s": 1.0, "gen_tps": None, "prompt_sha256": "0" * 64}
    with pytest.raises(ValueError):
        regrade({"scenario_sha256": "x", "results": [r], **summarize([r])}, SCEN)


def test_parametric_references_pass_their_own_graders():
    """Autoconsistência do LAB v2 paramétrico: todo gabarito (resposta de referência) precisa ser aprovado."""
    p = SCEN.with_name("lab-v2-param.jsonl")
    sc = load_scenarios(p, "all")
    assert len(sc) >= 360 and all("reference" in s for s in sc)
    bad = []
    for s in sc:
        if s["family"] == "codigo" and int(s["id"][-3:]) >= 6:
            continue  # executar 40 programas é lento; amostra 2 de cada função
        res = [grade(c, s["reference"], []) for c in s["checks"]]
        if not all(o.passed for o in res):
            bad.append((s["id"], [o.detail for o in res]))
    assert not bad, bad[:5]
