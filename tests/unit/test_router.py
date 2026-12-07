import pytest

from orakion.core.classifier import TaskProfile
from orakion.errors import InsufficientResources, NoModelAvailable
from orakion.inference.planner import HardwareBudget, plan_launch
from orakion.inference.router import route
from tests.conftest import make_gguf

GIB = 1024**3


def _report(m, label, pass_rate, by_cat, split="dev", thinking=False, tps=5.0):
    return {"label": label, "lab_version": "lab-v1", "scenario_sha256": "x", "run_at": "t",
            "config": {"split": split, "thinking": thinking, "effort": "medium"},
            "model": {"sha256": m.sha256}, "passed": int(pass_rate * 10), "total": 10, "pass_rate": pass_rate,
            "wilson95": [0, 1], "by_category": {k: {"passed": int(v * 10), "total": 10} for k, v in by_cat.items()},
            "gen_tps_mean": tps, "latency_s": {"p50": 1}, "peak_rss_gib": 1, "hardware": {}}


@pytest.fixture
def two_models(ctx_factory, tmp_path):
    ctx = ctx_factory()
    small = ctx.catalog.ready_models()[0]
    big = ctx.catalog.import_file(make_gguf(tmp_path / "big.gguf", name="big", n=2**22), license="MIT", source="x")
    return ctx, small, big


def test_unevaluated_ranked_by_tier_then_size(two_models):
    ctx, small, big = two_models
    ctx.catalog.update_profile(small.id, tier="professional")
    d = route(ctx.catalog, 4096, budget=HardwareBudget(64))
    assert d.model.id == small.id and not d.fallback


def test_lab_quality_beats_tier(two_models):
    ctx, small, big = two_models
    ctx.catalog.update_profile(big.id, tier="professional")
    ctx.catalog.attach_evaluation(small.id, _report(small, "s", 0.9, {"programacao": 0.9}))
    ctx.catalog.attach_evaluation(big.id, _report(big, "b", 0.5, {"programacao": 0.4}))
    d = route(ctx.catalog, 4096, profile=TaskProfile("code", "medium", False), budget=HardwareBudget(64))
    assert d.model.id == small.id and "programacao=0.9" in d.reason


def test_category_specific_routing(two_models):
    ctx, small, big = two_models
    ctx.catalog.attach_evaluation(small.id, _report(small, "s", 0.8, {"programacao": 0.9, "linguagem": 0.5}))
    ctx.catalog.attach_evaluation(big.id, _report(big, "b", 0.8, {"programacao": 0.6, "linguagem": 0.95}))
    b = HardwareBudget(64)
    assert route(ctx.catalog, 4096, profile=TaskProfile("code", "high", True), budget=b).model.id == small.id
    assert route(ctx.catalog, 4096, profile=TaskProfile("general", "low", False), budget=b).model.id == big.id


def test_fallback_when_best_does_not_fit(two_models):
    ctx, small, big = two_models
    ctx.catalog.attach_evaluation(big.id, _report(big, "b", 0.95, {}))
    ctx.catalog.attach_evaluation(small.id, _report(small, "s", 0.5, {}))
    lo, hi = 0.0, 64.0  # menor RAM em que o pequeno cabe (bisseção)
    for _ in range(60):
        mid = (lo + hi) / 2
        if plan_launch(small.size_bytes, small.architecture_meta, HardwareBudget(mid), 4096).feasible:
            hi = mid
        else:
            lo = mid
    ram = hi
    assert not plan_launch(big.size_bytes, big.architecture_meta, HardwareBudget(ram), 4096).feasible
    d = route(ctx.catalog, 4096, budget=HardwareBudget(ram))
    assert d.model.id == small.id and d.fallback and "capacidade reduzida" in d.notice


def test_nothing_fits(two_models):
    ctx, *_ = two_models
    with pytest.raises(InsufficientResources):
        route(ctx.catalog, 4096, budget=HardwareBudget(1.0))


def test_manual_routing_prefers_selected(two_models):
    ctx, small, big = two_models
    ctx.catalog.attach_evaluation(big.id, _report(big, "b", 0.99, {}))
    ctx.catalog.select(small.id)
    assert route(ctx.catalog, 4096, budget=HardwareBudget(64), manual=True).model.id == small.id
    assert route(ctx.catalog, 4096, budget=HardwareBudget(64), manual=False).model.id == big.id


def test_instant_mode_trades_little_quality_for_speed(two_models):
    ctx, small, big = two_models
    ctx.catalog.attach_evaluation(big.id, _report(big, "b", 0.80, {}, tps=2.0))
    ctx.catalog.attach_evaluation(small.id, _report(small, "s", 0.75, {}, tps=15.0))
    b = HardwareBudget(64)
    assert route(ctx.catalog, 4096, budget=b, mode="equilibrado").model.id == big.id
    assert route(ctx.catalog, 4096, budget=b, mode="instantaneo").model.id == small.id


def test_vision_requires_vision_role(two_models):
    ctx, small, big = two_models
    with pytest.raises(NoModelAvailable):
        route(ctx.catalog, 4096, profile=TaskProfile("vision", "low", False), budget=HardwareBudget(64))
    ctx.catalog.update_profile(big.id, roles=["general", "vision"])
    assert route(ctx.catalog, 4096, profile=TaskProfile("vision", "low", False),
                 budget=HardwareBudget(64)).model.id == big.id


def test_subset_runs_do_not_count_as_quality(two_models):
    """Uma execução só nas falhas (ex.: 3/3 com raciocínio) não pode virar a 'qualidade' do modelo."""
    from orakion.inference.router import quality

    ctx, small, big = two_models
    ctx.catalog.attach_evaluation(big.id, _report(big, "full", 0.6, {"programacao": 0.6}))
    sub = _report(big, "fails", 1.0, {"programacao": 1.0}, thinking=False)
    sub["config"]["ids"] = ["code-001"]
    m = ctx.catalog.attach_evaluation(big.id, sub)
    q, why = quality(m, "code", False)
    assert q == 0.6 and "full" in why


def _full(ctx, m, q):
    ctx.catalog.attach_evaluation(m.id, _report(m, "dev", q, {}))
    ctx.catalog.attach_evaluation(m.id, _report(m, "hold", q, {}, split="holdout"))


def test_lab_only_never_serves_product(two_models):
    from orakion.errors import PolicyDenied

    ctx, small, big = two_models
    _full(ctx, big, 0.99)
    ctx.catalog.restrict(big.id, ["lab_only"], "restrito ao laboratório")
    d = route(ctx.catalog, 4096, budget=HardwareBudget(64))
    assert d.model.id == small.id
    ctx.catalog.select(big.id)
    with pytest.raises(PolicyDenied):
        route(ctx.catalog, 4096, budget=HardwareBudget(64), manual=True)


def test_experimental_primary_beats_complementary_except_vision_and_fallback(two_models, tmp_path):
    ctx, small, big = two_models
    _full(ctx, small, 0.95)
    _full(ctx, big, 0.90)
    ctx.catalog.authorize_experimental(big.id, "modelo principal do proprietário",
                                       roles=["general", "reasoning", "code"], config={"reasoning_effort": "low"})
    ctx.catalog.authorize_experimental(small.id, "complementar: visão e contingência", roles=["vision", "fallback"])
    d = route(ctx.catalog, 4096, budget=HardwareBudget(64))
    assert d.model.id == big.id  # principal, embora o complementar tenha nota maior
    m = ctx.catalog.get(big.id)
    m.size_bytes = 40 * 1024**3  # simula um principal que não cabe na RAM disponível
    ctx.db.execute("UPDATE model_manifests SET manifest_json=? WHERE id=?", (m.model_dump_json(), big.id))
    d = route(ctx.catalog, 4096, budget=HardwareBudget(16))  # principal não cabe → contingência
    assert d.model.id == small.id and d.fallback


def test_effort_comes_from_owner_authorization(two_models):
    from orakion.core.orchestrator import effort_for

    ctx, small, big = two_models
    _full(ctx, big, 0.9)
    m = ctx.catalog.authorize_experimental(big.id, "principal com esforço baixo", config={"reasoning_effort": "low"})
    assert effort_for(m, "equilibrado") == "low" and effort_for(m, "profundo") == "medium"
    assert effort_for(small, "equilibrado") == "medium" and effort_for(small, "profundo") == "high"
