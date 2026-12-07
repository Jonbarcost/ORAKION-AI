import threading

import pytest

from orakion.core.modes import MODES, get_mode
from orakion.core.orchestrator import build_context
from orakion.errors import InvalidRequest, NotFound, NotImplementedCapability
from orakion.inference.base import CancelToken
from orakion.storage.db import LOCAL_USER_ID
from tests.conftest import ScriptedEngine


def run(ctx, text, **kw):
    return list(ctx.chat.chat(text, **kw))


def test_successful_chat_persists_with_evidence(ctx_factory):
    ctx = ctx_factory()
    evs = run(ctx, "Olá?", mode="instantaneo")
    assert evs[0]["type"] == "task"
    done = evs[-1]
    assert done["type"] == "done" and done["status"] == "succeeded"
    text = "".join(e["text"] for e in evs if e["type"] == "delta")
    msgs = ctx.sessions.messages(evs[0]["session_id"], LOCAL_USER_ID)
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["content"] == text and msgs[1]["id"] == done["message_id"]
    assert msgs[1]["metrics"]["model_sha256"] == ctx.catalog.selected().sha256
    task = ctx.tasks.get(done["task_id"])
    assert [s["to_state"] for s in task["steps"]] == ["pending", "running", "succeeded"]
    actions = [e["action"] for e in ctx.audit.tail(20)]
    assert "task.completed" in actions and ctx.audit.verify().ok


def test_mode_changes_real_parameters(ctx_factory):
    eng = ScriptedEngine()
    ctx = ctx_factory(engine=eng)
    run(ctx, "a", mode="instantaneo")
    run(ctx, "b", mode="profundo")
    p1, p2 = eng.calls[0][1], eng.calls[1][1]
    assert (p1.max_tokens, p1.temperature) == (256, 0.3)
    assert (p2.max_tokens, p2.temperature) == (2048, 0.5)
    assert "etapas" in eng.calls[1][0][0].content


def test_unimplemented_modes_refuse(ctx_factory):
    ctx = ctx_factory()
    for key in ("especialista", "operacional", "auditoria"):
        with pytest.raises(NotImplementedCapability):
            run(ctx, "x", mode=key)
    with pytest.raises(InvalidRequest):
        get_mode("inexistente")
    with pytest.raises(InvalidRequest):
        run(ctx, "   ")


def test_cancel_midstream_persists_partial(ctx_factory):
    gate = threading.Event()
    eng = ScriptedEngine(tokens=[f"t{i} " for i in range(50)], block_event=gate)
    ctx = ctx_factory(engine=eng)
    tok = CancelToken()
    out = []
    gen = ctx.chat.chat("conte até 50", cancel=tok)
    for ev in gen:
        out.append(ev)
        if ev["type"] == "task":
            gate.set()
        if sum(1 for e in out if e["type"] == "delta") == 3:
            tok.cancel()
    done = out[-1]
    assert done["status"] == "cancelled"
    msg = ctx.sessions.get_message(done["message_id"], LOCAL_USER_ID)
    assert msg["status"] == "cancelled" and msg["content"].startswith("t0 t1 t2")
    assert ctx.tasks.get(done["task_id"])["state"] == "cancelled"


def test_cancel_before_engine_slot(ctx_factory):
    ctx = ctx_factory()
    tok = CancelToken()
    ctx.chat._gen_lock.acquire()  # motor ocupado por outra tarefa
    try:
        gen = ctx.chat.chat("x", cancel=tok)
        first = next(gen)
        tok.cancel()
        rest = list(gen)
    finally:
        ctx.chat._gen_lock.release()
    assert rest[-1]["status"] == "cancelled"
    assert ctx.tasks.get(first["task_id"])["state"] == "cancelled"


def test_engine_failure_marks_task_failed(ctx_factory):
    ctx = ctx_factory(engine=ScriptedEngine(tokens=["a", "b", "c"], fail_after=2))
    evs = run(ctx, "x")
    assert evs[-1]["type"] == "error" and evs[-1]["code"] == "ORK_ENGINE_CRASHED"
    t = ctx.tasks.get(evs[-1]["task_id"])
    assert t["state"] == "failed" and t["error_code"] == "ORK_ENGINE_CRASHED"
    msgs = ctx.sessions.messages(evs[0]["session_id"], LOCAL_USER_ID)
    assert msgs[-1]["status"] == "failed" and msgs[-1]["content"] == "ab"


def test_timeout_with_partial_answer_is_marked_incomplete(ctx_factory, monkeypatch):
    import orakion.core.modes as modes

    monkeypatch.setitem(modes.MODES, "instantaneo", modes.CognitiveMode(
        "instantaneo", "Instantâneo", True, max_tokens=50, timeout_s=0.3))
    ctx = ctx_factory(engine=ScriptedEngine(tokens=["x"] * 50, delay=0.05))
    evs = run(ctx, "x", mode="instantaneo")
    done = evs[-1]
    assert done["type"] == "done" and done["status"] == "succeeded"
    assert done["metrics"]["incomplete"] is True and "tempo" in done["metrics"]["incomplete_reason"]
    assert any(e["type"] == "notice" and e.get("kind") == "incomplete" for e in evs)


def test_timeout_without_answer_fails_with_budget_error(ctx_factory, monkeypatch):
    import orakion.core.modes as modes

    monkeypatch.setitem(modes.MODES, "instantaneo", modes.CognitiveMode(
        "instantaneo", "Instantâneo", True, max_tokens=50, timeout_s=0.3))
    gate = threading.Event()  # nunca liberado: o motor não entrega nada antes do tempo limite
    ctx = ctx_factory(engine=ScriptedEngine(tokens=["x"] * 5, block_event=gate))
    evs = run(ctx, "x", mode="instantaneo")
    assert evs[-1]["type"] == "error" and evs[-1]["code"] == "ORK_BUDGET_EXCEEDED"
    assert ctx.tasks.get(evs[-1]["task_id"])["state"] == "failed"


def test_length_finish_is_marked_incomplete(ctx_factory):
    eng = ScriptedEngine(tokens=["a"] * 10, finish="length")
    ctx = ctx_factory(engine=eng)
    done = run(ctx, "x", mode="instantaneo")[-1]
    assert done["status"] == "succeeded" and done["metrics"]["incomplete"] is True
    assert "tokens" in done["metrics"]["incomplete_reason"]


def test_no_model_gives_actionable_error(ctx_factory):
    ctx = ctx_factory(with_model=False)
    evs = run(ctx, "x")
    assert evs[-1]["code"] == "ORK_NO_MODEL" and "orakion models import" in evs[-1]["message"]


def test_session_isolation(ctx_factory):
    ctx = ctx_factory()
    evs = run(ctx, "segredo do usuário local")
    with pytest.raises(NotFound):
        list(ctx.chat.chat("x", session_id=evs[0]["session_id"], user_id="usr_outro"))
    assert ctx.sessions.search("usr_outro", "segredo") == []
    assert ctx.sessions.search(LOCAL_USER_ID, "segredo")


def test_context_excludes_cancelled_and_respects_budget():
    mode = MODES["instantaneo"]
    hist = [{"role": "user", "content": "a" * 10, "status": "complete"},
            {"role": "assistant", "content": "lixo", "status": "cancelled"}]
    hist += [{"role": "user", "content": f"m{i}", "status": "complete"} for i in range(10)]
    msgs = build_context(hist, mode)
    assert msgs[0].role == "system"
    assert len(msgs) == 1 + mode.history_messages
    assert all("lixo" not in m.content for m in msgs)


def test_restart_marks_running_tasks_interrupted(ctx_factory, home):
    ctx = ctx_factory()
    t = ctx.tasks.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    ctx.tasks.transition(t["id"], "running")
    ctx.db.close()
    ctx2 = ctx_factory()
    assert t["id"] in ctx2.recovered_tasks
    assert ctx2.tasks.get(t["id"])["state"] == "interrupted"


def test_history_search_and_export(ctx_factory):
    ctx = ctx_factory()
    evs = run(ctx, "Quero falar sobre câmeras de segurança")
    sid = evs[0]["session_id"]
    assert ctx.sessions.search(LOCAL_USER_ID, "cameras")  # remove_diacritics
    md = ctx.sessions.export(sid, LOCAL_USER_ID, "md")
    assert "câmeras" in md and "ORAKION AI" in md
