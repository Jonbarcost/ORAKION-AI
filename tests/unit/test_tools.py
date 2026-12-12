"""Ferramentas de verificação (ADR-0016, ORA-8): calculadora, simulador x86 e ciclo agente."""

from __future__ import annotations

import json
import random

import pytest

from orakion.inference.base import StreamEvent
from orakion.inference.profiles import PROFILES
from orakion.tools.calc import CalcError, calculate
from orakion.tools.registry import execute, schemas
from orakion.tools.x86sim import SimError, simulate
from tests.conftest import ScriptedEngine

M32 = 0xFFFFFFFF


def s32(v):
    v &= M32
    return v - (1 << 32) if v >> 31 else v


# ---------------------------------------------------------------- calculadora
def test_calc_c_semantics_and_registers():
    r = {x["expr"]: x["value"] for x in calculate(
        "cdiv(-17,5); cmod(-17,5); -17//5; -17%5; s32(0xFFFFFFFF); u32(-1); hi32(17*0xAAAAAAAB)>>2; 7/2")["results"]}
    assert r["cdiv(-17,5)"] == "-3" and r["cmod(-17,5)"] == "-2"
    assert r["-17//5"] == "-4" and r["-17%5"] == "3"
    assert r["s32(0xFFFFFFFF)"] == "-1" and r["u32(-1)"] == "4294967295"
    assert r["hi32(17*0xAAAAAAAB)>>2"] == "2"
    assert r["7/2"] == "7/2"  # fração exata, sem ponto flutuante


@pytest.mark.parametrize("bad", ["__import__('os')", "open('x')", "(1).__class__", "2**100000", "1/0", "a+1"])
def test_calc_rejects_unsafe_or_invalid(bad):
    with pytest.raises(CalcError):
        calculate(bad)


# ---------------------------------------------------------------- simulador
CONDS = {
    "e": lambda a, b: a == b, "ne": lambda a, b: a != b,
    "a": lambda a, b: (a & M32) > (b & M32), "ae": lambda a, b: (a & M32) >= (b & M32),
    "b": lambda a, b: (a & M32) < (b & M32), "be": lambda a, b: (a & M32) <= (b & M32),
    "g": lambda a, b: s32(a) > s32(b), "ge": lambda a, b: s32(a) >= s32(b),
    "l": lambda a, b: s32(a) < s32(b), "le": lambda a, b: s32(a) <= s32(b),
}


def test_cmp_and_setcc_match_signed_and_unsigned_semantics():
    rnd = random.Random(1)
    edge = [0, 1, -1, 0x7FFFFFFF, -0x80000000, 5, -5]
    pairs = [(a, b) for a in edge for b in edge] + [(rnd.getrandbits(32), rnd.getrandbits(32)) for _ in range(150)]
    for cc, ref in CONDS.items():
        code = f"cmp edi, esi\nset{cc} al\nmovzx eax, al\nret"
        for a, b in pairs:
            got = simulate(code, {"edi": a & M32, "esi": b & M32})["eax"]["unsigned"]
            assert got == int(ref(a & M32, b & M32)), (cc, a, b)


def test_arithmetic_and_shifts_match_python():
    rnd = random.Random(2)
    for _ in range(300):
        a, b = rnd.getrandbits(32), rnd.getrandbits(5)
        r = simulate("mov eax, edi\nadd eax, esi\nret", {"edi": a, "esi": b})["eax"]["unsigned"]
        assert r == (a + b) & M32
        r = simulate("mov eax, edi\nsar eax, cl\nret", {"edi": a, "ecx": b})["eax"]["signed"]
        assert r == s32(a) >> b
        r = simulate("mov eax, edi\nimul eax, esi\nret", {"edi": a, "esi": b})["eax"]["unsigned"]
        assert r == (s32(a) * b) & M32


def test_partial_register_writes():
    out = simulate("mov rax, -1\nmov eax, 5\nret")["rax"]["hex"]
    assert out == "0x5"  # 32 bits zera os altos
    out = simulate("mov rax, -1\nmov al, 5\nret")["rax"]["hex"]
    assert out == "0xffffffffffffff05"  # 8 bits preserva


def test_battery_routines():
    p3 = "mov eax, edi\nmov edx, 0xAAAAAAAB\nmul edx\nshr edx, 2\nmov eax, edx\nret"
    assert simulate(p3, {"edi": 17})["eax"]["unsigned"] == 2
    p4 = "cmp edi, esi\njb .L\nmov eax, edi\nret\n.L: mov eax, esi\nret"
    assert simulate(p4, {"edi": -1, "esi": 5})["eax"]["signed"] == -1
    assert simulate(p4, {"edi": 2, "esi": 7})["eax"]["signed"] == 7


def test_division_by_zero_and_overflow_are_reported():
    with pytest.raises(SimError, match="por zero"):
        simulate("xor ecx, ecx\nmov eax, 1\ncdq\nidiv ecx\nret")
    with pytest.raises(SimError, match="não cabe"):
        simulate("mov eax, 0x80000000\ncdq\nmov ecx, -1\nidiv ecx\nret")


def test_infinite_loop_stops():
    r = simulate(".L: jmp .L")
    assert "parou" in r["stopped"]


# ---------------------------------------------------------------- registro
def test_registry_schemas_and_errors_never_raise():
    names = {s["function"]["name"] for s in schemas()}
    assert {"calcular", "simular_x86"} <= names
    assert execute("calcular", '{"expression": "2+2"}')["result"]["results"][0]["value"] == "4"
    assert not execute("nao_existe", "{}")["ok"]
    assert not execute("calcular", "não é json")["ok"]
    assert not execute("simular_x86", {"code": "call printf"})["ok"]


# ---------------------------------------------------------------- ciclo agente
class ToolEngine(ScriptedEngine):
    """Dupla de teste: na 1ª chamada pede a ferramenta; na 2ª responde com o que a ferramenta devolveu."""

    def stream_chat(self, messages, params, cancel):
        self.calls.append((messages, params))
        if len(self.calls) == 1:
            args = {"code": "mov eax, edi\nmov edx, 0xAAAAAAAB\nmul edx\nshr edx, 2\nmov eax, edx\nret",
                    "registers": {"edi": 17}}
            yield StreamEvent("tool_call", tool_call={"id": "c1", "name": "simular_x86",
                                                      "arguments": json.dumps(args)})
            yield StreamEvent("done", finish_reason="tool_calls")
            return
        tool_msg = next(m for m in messages if m.role == "tool")
        value = json.loads(tool_msg.content)["result"]["eax"]["unsigned"]
        yield StreamEvent("delta", text=f"f(17) = {value}")
        yield StreamEvent("done", finish_reason="stop", usage={"completion_tokens": 3})


def test_agent_loop_runs_tool_and_answers_from_result(ctx_factory, monkeypatch):
    monkeypatch.setitem(PROFILES, "default", PROFILES["qwen2.5"])  # família com suporte a ferramentas
    eng = ToolEngine()
    ctx = ctx_factory(engine=eng)
    evs = list(ctx.chat.chat("O que faz: mov eax, edi / mul edx? Quanto vale f(17)?", mode="equilibrado"))
    done = evs[-1]
    assert done["status"] == "succeeded"
    assert "".join(e["text"] for e in evs if e["type"] == "delta") == "f(17) = 2"
    assert [e["phase"] for e in evs if e["type"] == "tool"] == ["start", "done"]
    assert done["metrics"]["tool_calls"] == 1
    first_params = eng.calls[0][1]
    assert first_params.tools and "simular_x86" in json.dumps(first_params.tools)
    assert "ferramentas de verificação" in eng.calls[0][0][0].content


def test_tools_not_sent_for_plain_chat(ctx_factory, monkeypatch):
    monkeypatch.setitem(PROFILES, "default", PROFILES["qwen2.5"])
    eng = ScriptedEngine(tokens=["oi"])
    ctx = ctx_factory(engine=eng)
    list(ctx.chat.chat("bom dia, tudo bem?", mode="instantaneo"))
    assert eng.calls[0][1].tools is None


class EndlessToolEngine(ScriptedEngine):
    """Dupla de teste: enquanto houver ferramentas disponíveis, pede outra; sem ferramentas, responde."""

    def stream_chat(self, messages, params, cancel):
        self.calls.append((messages, params))
        if params.tools:
            yield StreamEvent("tool_call", tool_call={"id": f"c{len(self.calls)}", "name": "calcular",
                                                      "arguments": json.dumps({"expression": "6*7"})})
            yield StreamEvent("done", finish_reason="tool_calls")
            return
        yield StreamEvent("delta", text="Pelas contas já feitas: 42.")
        yield StreamEvent("done", finish_reason="stop", usage={"completion_tokens": 6})


def test_tool_limit_still_gives_a_final_answer(ctx_factory, monkeypatch):
    """Regressão (Kaggle 2026-12-12, rac-007): ao esgotar as rodadas de ferramenta a resposta saía VAZIA."""
    monkeypatch.setitem(PROFILES, "default", PROFILES["qwen2.5"])
    eng = EndlessToolEngine()
    ctx = ctx_factory(engine=eng)
    evs = list(ctx.chat.chat("Quanto é 6*7? Confira com a calculadora.", mode="equilibrado"))
    text = "".join(e["text"] for e in evs if e["type"] == "delta")
    assert text == "Pelas contas já feitas: 42."
    assert evs[-1]["status"] == "succeeded"
    assert evs[-1]["metrics"]["tool_calls"] == 4  # o limite continua valendo
    assert eng.calls[-1][1].tools is None  # a última passada é sem ferramentas
    assert "Responda agora" in eng.calls[-1][0][-1].content
