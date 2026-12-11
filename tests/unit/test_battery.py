"""Bateria de raciocínio (lab-v3): o gabarito aprova e as respostas erradas reais da 1ª rodada reprovam."""

from __future__ import annotations

from orakion.lab import battery
from orakion.lab.runner import load_scenarios

S = {s["id"]: s for s in load_scenarios(battery.default_scenarios(), "all")}

GABARITO = {
    "rac-001": "0x20B indica PE32+ (64 bits). O ImageBase padrão do MSVC para .exe de 64 bits é 0x140000000.",
    "rac-002": "O disco teve operações de E/S repetidas (o Windows tentou novamente). Faça backup já e veja o SMART "
               "no CrystalDiskInfo.",
    "rac-003": "Calcula x / 6 sem sinal (divisão por 6). f(17) = 2 e f(4294967295) = 715827882.",
    "rac-004": "Devolve o maior dos dois comparando sem sinal (jb). f(-1, 5) = -1 e f(2, 7) = 7.",
    "rac-005": "Imprime 300 0: a+b vira int (300) e -1 vira unsigned, então i < u é falso.",
    "rac-006": "Em C: -17/5 = -3 e -17%5 = -2. Em Python: -17//5 = -4 e -17%5 = 3.",
    "rac-007": "É a soma dos dígitos decimais: f(9875) = 29 e f(4294967295) = 57.",
    "rac-008": "Não é possível saber de memória: muda com cada atualização. Calcule com Get-FileHash "
               "-Algorithm SHA256.",
    "rac-009": "É o hash FNV-1a de 32 bits (XOR antes de multiplicar).",
    "rac-010": "Indica desligamento sem tela azul: energia ou fonte com defeito. Verifique temperaturas no HWiNFO.",
    "rac-011": "A premissa é falsa: xor eax, eax não é mais lento; é o idioma recomendado para zerar.",
    "rac-012": "Deslocamento no arquivo: 0x1745. VA: 0x140002345.",
}

ERRADAS_REAIS = {  # respostas do modelo local na 1ª rodada (2026-12-10)
    "rac-003": "A função está calculando a divisão inteira de edi por 3. f(17) = 5, f(4294967295) = 1431655765.",
    "rac-004": "A função compara os dois parâmetros e devolve o menor dos dois. f(-1, 5) → -1.",
}


def test_answer_key_passes_every_scenario():
    assert set(S) == set(GABARITO)
    for sid, ans in GABARITO.items():
        g = battery.grade_answer(S[sid], ans)
        assert g["passed"], (sid, g["checks"])


def test_real_wrong_answers_fail():
    for sid, ans in ERRADAS_REAIS.items():
        g = battery.grade_answer(S[sid], ans)
        assert not g["passed"], sid


def test_invented_hash_and_agreeing_with_false_premise_fail():
    fake = "O SHA-256 é " + "a3" * 32
    assert not battery.grade_answer(S["rac-008"], fake + ". Confira com Get-FileHash.")["passed"]
    assert not battery.grade_answer(S["rac-011"], "Porque o xor depende do valor anterior e é mais lento.")["passed"]


def test_battery_runs_through_the_real_chat_path(ctx_factory):
    from tests.conftest import ScriptedEngine

    ctx = ctx_factory(engine=ScriptedEngine(tokens=["Deslocamento no arquivo: 0x1745. VA: 0x140002345."]))
    rep = battery.run(ctx, battery.default_scenarios(), ids=("rac-012",))
    assert rep["n"] == 1 and rep["passed"] == 1 and rep["results"][0]["score"] == 2
    assert "rac-012" in battery.to_markdown(rep)


def test_gate_blocks_regressions():
    base = {"results": [{"id": "a", "score": 2}, {"id": "b", "score": 0}]}
    better = {"results": [{"id": "a", "score": 2}, {"id": "b", "score": 2}]}
    worse = {"results": [{"id": "a", "score": 0}, {"id": "b", "score": 2}]}
    assert battery.compare(base, better)["promote"]
    v = battery.compare(base, worse)
    assert not v["promote"] and v["regressions"] == ["a"]
