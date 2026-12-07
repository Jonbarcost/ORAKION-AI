"""Orçamento de raciocínio (ADR-0012): reserva para a resposta, tempo, síntese resumida e cancelamento."""

from orakion.core.reasoning import ReasoningMeter, plan_budget, synthesis_instruction
from orakion.inference.base import CancelToken
from orakion.inference.profiles import PROFILES
from tests.conftest import ScriptedEngine


def test_budget_reserves_answer_tokens():
    b = plan_budget("equilibrado", 4096, 768, 1200)
    assert b.answer_reserve == 768 and b.reasoning_tokens == 4096 - 768
    assert b.reasoning_time_s == 240  # teto do modo (< 60% do total)
    small = plan_budget("instantaneo", 600, 256, 180)
    assert small.answer_reserve == 300 and small.reasoning_tokens == 300  # reserva nunca passa de metade


def test_budget_time_adapts_to_measured_speed():
    slow = plan_budget("profundo", 8192, 2048, 3600, tokens_per_s=5.0)
    fast = plan_budget("profundo", 8192, 2048, 3600, tokens_per_s=100.0)
    assert slow.reasoning_time_s == 600  # teto do Profundo: não espera indefinidamente
    assert fast.reasoning_time_s < 100  # máquina rápida: sem espera desnecessária


def test_meter_tokens_time_and_notes():
    t = [0.0]
    b = plan_budget("equilibrado", 1000, 512, 1200)
    m = ReasoningMeter(b, clock=lambda: t[0])
    assert not m.observe("a" * 10)
    for _ in range(b.reasoning_tokens):
        if m.observe("x"):
            break
    assert m.exceeded == "tokens"
    m2 = ReasoningMeter(b, clock=lambda: t[0])
    t[0] = b.reasoning_time_s + 1
    assert m2.observe("y") and m2.exceeded == "time"
    m3 = ReasoningMeter(plan_budget("profundo", 8192, 2048, 3600))
    for i in range(3000):
        m3.observe(f"passo {i}. ")
    notes = m3.notes()
    assert notes.startswith("passo 0.") and "passo 2999." in notes and len(notes) < 2600
    assert "resumida" in synthesis_instruction(notes, "tokens")


def _reasoning_family(monkeypatch):
    # o GGUF de teste é da família "default": simula uma família que sempre raciocina (como o gpt-oss)
    monkeypatch.setitem(PROFILES, "default", PROFILES["gpt-oss"])


def test_runaway_reasoning_falls_back_to_summarized_answer(ctx_factory, monkeypatch):
    _reasoning_family(monkeypatch)
    eng = ScriptedEngine(tokens=["Resposta", " curta."], reasoning=["pensando "] * 5000)
    ctx = ctx_factory(engine=eng)
    evs = list(ctx.chat.chat("x", mode="instantaneo"))
    done = evs[-1]
    assert done["status"] == "succeeded"
    assert "".join(e["text"] for e in evs if e["type"] == "delta") == "Resposta curta."
    met = done["metrics"]
    assert met["answer_mode"] == "resumida" and met["passes"] == 2 and met["reasoning_exceeded"] == "tokens"
    assert met["reasoning_tokens"] == met["reasoning_budget"]["reasoning_tokens"]  # parou no orçamento
    assert any(e["type"] == "notice" and e.get("kind") == "summarized" for e in evs)
    (m1, p1), (m2, p2) = eng.calls
    assert "Notas parciais" in m2[-1].content and "pensando" in m2[-1].content
    assert p2.reasoning_effort == "low" and p2.max_tokens < p1.max_tokens
    # o raciocínio nunca é persistido: a mensagem salva tem só a resposta
    msgs = ctx.sessions.messages(evs[0]["session_id"], "usr_local")
    assert msgs[-1]["content"] == "Resposta curta." and "pensando" not in msgs[-1]["content"]


def test_reasoning_within_budget_has_single_pass(ctx_factory, monkeypatch):
    _reasoning_family(monkeypatch)
    eng = ScriptedEngine(tokens=["ok"], reasoning=["breve "] * 20)
    ctx = ctx_factory(engine=eng)
    done = list(ctx.chat.chat("x", mode="instantaneo"))[-1]
    assert done["status"] == "succeeded" and len(eng.calls) == 1
    assert done["metrics"]["reasoning_exceeded"] is None and "answer_mode" not in done["metrics"]


def test_cancel_during_reasoning_is_immediate_and_no_fallback(ctx_factory, monkeypatch):
    _reasoning_family(monkeypatch)
    eng = ScriptedEngine(tokens=["nunca"], reasoning=["r"] * 100000)
    ctx = ctx_factory(engine=eng)
    tok = CancelToken()
    out = []
    for ev in ctx.chat.chat("x", mode="instantaneo", cancel=tok):
        out.append(ev)
        if ev["type"] == "reasoning" or (ev["type"] == "route"):
            tok.cancel("user")
    assert out[-1]["status"] == "cancelled" and len(eng.calls) == 1
    # recuperação: a próxima pergunta, no mesmo motor, funciona normalmente
    done = list(ctx.chat.chat("y", mode="instantaneo"))[-1]
    assert done["status"] == "succeeded" and len(eng.calls) == 2
