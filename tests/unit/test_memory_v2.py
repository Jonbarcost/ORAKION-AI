"""Memória permanente v2 (M-0003): tipos, avaliação, curadoria, versões, validade, exportação e reinício."""

import pytest

from orakion.errors import InvalidRequest
from orakion.storage.db import LOCAL_USER_ID as U
from tests.conftest import ScriptedEngine


def test_types_provenance_and_restart(ctx_factory, home):
    ctx = ctx_factory()
    m = ctx.memory.remember(U, "O projeto Atlas usa PostgreSQL 17.", kind="fact", memory_type="projeto",
                            project="Atlas", source_ref="conversa:1", evidence="informado pelo usuário")
    assert (m["memory_type"], m["project"], m["version"], m["verification"]) == ("projeto", "Atlas", 1,
                                                                                  "user_confirmed")
    with pytest.raises(InvalidRequest):
        ctx.memory.remember(U, "x", memory_type="projeto")  # projeto exige nome
    ctx.db.close()
    # reinício: outro contexto sobre o mesmo ORAKION_HOME recupera a memória
    ctx2 = ctx_factory()
    got = ctx2.memory.recall(U, "Qual banco o projeto Atlas usa?")
    assert [x.id for x in got] == [m["id"]] and got[0].memory_type == "projeto"


def test_assess_new_known_contradiction_correction(ctx_factory):
    ctx = ctx_factory()
    base = ctx.memory.teach(U, "O servidor de backup fica no rack 3 do datacenter Leste.")
    assert base["action"] == "saved" and base["assessment"]["status"] == "nova"
    again = ctx.memory.teach(U, "O servidor de backup fica no rack 3 do datacenter Leste")
    assert again["action"] == "known" and again["memory"]["id"] == base["memory"]["id"]
    contra = ctx.memory.teach(U, "O servidor de backup fica no rack 5 do datacenter Leste.")
    assert contra["assessment"]["status"] == "contradicao" and contra["action"] == "pending"
    assert contra["memory"]["status"] == "pending"
    assert ctx.memory.get(base["memory"]["id"], U)["status"] == "active"  # nada muda sem decisão do usuário
    corr = ctx.memory.teach(U, "Correção: o servidor de backup fica no rack 4.")
    assert corr["action"] == "corrected" and corr["memory"]["version"] == 2
    assert corr["memory"]["content"] == "o servidor de backup fica no rack 4."
    assert ctx.memory.get(base["memory"]["id"], U)["status"] == "superseded"
    hist = ctx.memory.history(corr["memory"]["id"], U)
    assert [h["version"] for h in hist] == [2, 1]


def test_ai_proposals_never_enter_context_until_approved(ctx_factory):
    ctx = ctx_factory()
    p = ctx.memory.propose(U, "O NVR do cliente Beta usa firmware 4.2.", evidence="inferido de uma resposta")
    assert p["status"] == "pending" and p["verification"] == "unverified"
    # mesmo pedindo 'active', origem da IA nasce pendente
    forced = ctx.memory.remember(U, "Fato inventado pela IA.", source_type="ai_proposed", status="active")
    assert forced["status"] == "pending"
    assert ctx.memory.recall(U, "firmware do NVR do cliente Beta") == []
    ok = ctx.memory.approve(p["id"], U, verified=True)
    assert ok["status"] == "active" and ok["verification"] == "verified"
    assert [x.id for x in ctx.memory.recall(U, "firmware do NVR do cliente Beta")] == [p["id"]]
    r = ctx.memory.reject(forced["id"], U)
    assert r["status"] == "rejected"
    with pytest.raises(InvalidRequest):
        ctx.memory.approve(forced["id"], U)


def test_operational_learning_requires_confirmation(ctx_factory):
    ctx = ctx_factory()
    unverified = ctx.memory.record_experience(U, "Câmera sem imagem no NVR", "Trocar o cabo PoE", verified=False)
    assert unverified["status"] == "pending" and unverified["kind"] == "solution"
    verified = ctx.memory.record_experience(U, "Disco do NVR não grava", "Formatar o HD pelo menu do NVR",
                                            verified=True, evidence="testado pelo técnico em 07/12")
    assert verified["status"] == "active" and verified["verification"] == "verified"
    assert verified["memory_type"] == "procedimental"
    got = ctx.memory.recall(U, "o disco do NVR não grava")
    assert [x.id for x in got] == [verified["id"]]


def test_outdated_and_expired_are_not_recalled(ctx_factory):
    ctx = ctx_factory()
    a = ctx.memory.remember(U, "A senha do Wi-Fi de visitantes muda toda segunda-feira.", kind="fact")
    ctx.memory.mark_outdated(a["id"], U)
    b = ctx.memory.remember(U, "O plantão desta semana é do técnico Rui.", expires_at="2000-01-01T00:00:00Z")
    assert ctx.memory.recall(U, "Wi-Fi visitantes segunda") == []
    assert ctx.memory.recall(U, "plantão semana técnico") == []
    assert ctx.memory.get(b["id"], U)["status"] == "active"


def test_export_import_and_stats(ctx_factory):
    ctx = ctx_factory()
    ctx.memory.remember(U, "Prefiro respostas em tópicos.", kind="preference")
    ctx.memory.remember(U, "O rack principal tem 42U.", kind="fact")
    ctx.memory.propose(U, "Proposta pendente.")
    data = ctx.memory.export(U)
    assert data["format"] == "orakion-memory/1" and len(data["memories"]) == 3
    st = ctx.memory.stats(U)
    assert st["by_status"] == {"active": 2, "pending": 1} and st["by_type"]["pessoal"] == 1
    assert ctx.memory.import_(U, data) == {"added": 0, "skipped": 3}  # já conhecidas: nada duplicado
    for m in ctx.memory.list(U):
        ctx.memory.forget(m["id"], U)
    assert ctx.memory.import_(U, data) == {"added": 2, "skipped": 1}  # pendente não é importada como ativa


def test_chat_explicit_teach_and_correction(ctx_factory):
    eng = ScriptedEngine(tokens=["Anotado."])
    ctx = ctx_factory(engine=eng)
    evs = list(ctx.chat.chat("Lembre que o gerador do prédio B é testado às sextas."))
    mem = next(e for e in evs if e["type"] == "memory")
    assert mem["action"] == "saved"
    # pedido só de memorização: confirmação determinística, sem chamar o modelo
    assert not eng.calls
    reply = "".join(e["text"] for e in evs if e["type"] == "delta")
    assert reply.startswith("Memorizado (novo)") and evs[-1]["status"] == "succeeded"
    # memorização + pergunta: o modelo responde e recebe o registro no contexto
    list(ctx.chat.chat("Lembre que o elevador é revisado em março. Quando é a revisão?"))
    assert "Memorizado (novo)" in eng.calls[-1][0][0].content
    evs = list(ctx.chat.chat("Correção: o gerador do prédio B é testado às quintas."))
    mem = next(e for e in evs if e["type"] == "memory")
    assert mem["action"] == "corrected"
    # a resposta da IA ("Anotado.") nunca vira memória
    assert all("Anotado" not in m["content"] for m in ctx.memory.list(U, include_inactive=True))
    evs = list(ctx.chat.chat("Memorize: minha senha é hunter2xyz"))
    assert next(e for e in evs if e["type"] == "memory")["action"] == "refused"
