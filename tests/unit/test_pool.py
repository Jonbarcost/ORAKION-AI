import pytest

from orakion.errors import InsufficientResources
from orakion.inference.planner import LaunchPlan
from tests.conftest import ScriptedEngine


def plan(ram):
    return LaunchPlan(True, "cpu", 4096, "f16", est_ram_gib=ram)


def make_pool(budget=10.0, max_resident=2):
    from orakion.inference.pool import ModelPool

    made = []

    def factory():
        e = ScriptedEngine()
        made.append(e)
        return e

    return ModelPool(factory, ram_budget_gib=budget, max_resident=max_resident), made


def test_loads_on_demand_and_reuses():
    pool, made = make_pool()
    with pool.acquire("a", "/a", plan(4)) as e1:
        assert e1.loaded_model() == "a"
    with pool.acquire("a", "/a", plan(4)) as e2:
        assert e2 is e1
    assert len(made) == 1 and pool.is_resident("a")


def test_lru_eviction_by_memory():
    pool, made = make_pool(budget=10.0)
    with pool.acquire("a", "/a", plan(6)):
        pass
    with pool.acquire("b", "/b", plan(3)):
        pass
    with pool.acquire("a", "/a", plan(6)):  # a mais recente
        pass
    with pool.acquire("c", "/c", plan(4)):  # precisa liberar: b é o menos recente
        pass
    res = {r["sha256"] for r in pool.resident()}
    assert res == {"a", "c"} or res == {"c"}
    assert any(e["event"] == "unloaded" and e["sha256"] == "b" for e in pool.events)


def test_max_resident():
    pool, _ = make_pool(budget=100, max_resident=1)
    with pool.acquire("a", "/a", plan(1)):
        pass
    with pool.acquire("b", "/b", plan(1)):
        pass
    assert [r["sha256"] for r in pool.resident()] == ["b"]


def test_models_in_use_are_not_evicted():
    pool, _ = make_pool(budget=10.0)
    with pool.acquire("a", "/a", plan(8)):
        with pytest.raises(InsufficientResources):
            with pool.acquire("b", "/b", plan(5)):
                pass


def test_plan_larger_than_budget_refused():
    pool, _ = make_pool(budget=4.0)
    with pytest.raises(InsufficientResources):
        with pool.acquire("a", "/a", plan(5)):
            pass
