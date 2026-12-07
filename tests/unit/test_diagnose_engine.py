"""`orakion diagnose --engine` (caminho do atalho "Diagnóstico ORAKION" no Windows) com dupla de teste do motor."""

from __future__ import annotations

from tests.conftest import ScriptedEngine


def test_engine_probe_runs_generation_and_cancellation(ctx_factory):
    from orakion.health.diagnose import run_diagnosis

    ctx = ctx_factory(engine=ScriptedEngine(tokens=["a"] * 60, delay=0.002))
    rep = run_diagnosis(ctx, engine=True)
    probe = rep["engine_probe"]
    assert probe.get("status") == "succeeded", probe
    assert probe.get("cancel_status") == "cancelled"
    assert "error" not in probe
