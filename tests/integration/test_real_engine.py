"""Prova operacional com motor real (llama.cpp) e pesos reais. Sem duplas de teste.

Requer: ORAKION_LLAMA_SERVER (binário) e ORAKION_TEST_MODEL (GGUF). Caso contrário: skipped.
"""

import os
import threading
import time
from pathlib import Path

import pytest

from orakion.inference.base import CancelToken
from orakion.storage.db import LOCAL_USER_ID

pytestmark = pytest.mark.engine

MODEL = os.environ.get("ORAKION_TEST_MODEL")
BIN = os.environ.get("ORAKION_LLAMA_SERVER")
if not (MODEL and BIN and Path(MODEL).is_file() and Path(BIN).is_file()):
    pytest.skip("motor real ou modelo ausente (defina ORAKION_LLAMA_SERVER e ORAKION_TEST_MODEL)",
                allow_module_level=True)


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    from orakion.app import create_app_context

    home = tmp_path_factory.mktemp("home")
    os.environ["ORAKION_HOME"] = str(home)
    c = create_app_context(home)  # política offline instalada
    c.catalog.import_file(MODEL, license="Apache-2.0", source="test", copy=False)
    yield c
    c.close()


def _engine(ctx):
    res = ctx.pool.resident()
    assert len(res) == 1, res
    return ctx.pool.engine_of(res[0]["sha256"])


def ask(ctx, text, **kw):
    evs = list(ctx.chat.chat(text, **kw))
    return evs, "".join(e["text"] for e in evs if e["type"] == "delta")


def test_real_factual_answer(ctx):
    evs, text = ask(ctx, "Qual é a capital do Brasil? Responda com uma frase curta.", mode="instantaneo", seed=7)
    assert evs[-1]["status"] == "succeeded", evs[-1]
    assert "Bras" in text and "lia" in text, text
    mt = evs[-1]["metrics"]
    assert mt["completion_tokens"] > 0 and mt["tokens_per_s"] > 0 and mt["ttft_ms"] > 0
    assert mt["engine"] == "llama.cpp/llama-server" and "version" in mt["engine_version"]


def test_streaming_is_incremental(ctx):
    evs, text = ask(ctx, "Liste cinco cores em português, uma por linha.", mode="instantaneo", seed=3)
    assert sum(1 for e in evs if e["type"] == "delta") >= 5


def test_real_cancellation_and_engine_reuse(ctx):
    tok = CancelToken()
    deltas = 0
    t_cancel = None
    out = []
    for ev in ctx.chat.chat("Escreva um texto longo, com pelo menos 800 palavras, sobre a história da computação.",
                            mode="profundo", cancel=tok, seed=1):
        out.append(ev)
        if ev["type"] == "delta":
            deltas += 1
            if deltas == 8:
                t_cancel = time.perf_counter()
                tok.cancel()
    latency = time.perf_counter() - t_cancel
    done = out[-1]
    assert done["status"] == "cancelled" and latency < 2.0, (done, latency)
    msg = ctx.sessions.get_message(done["message_id"], LOCAL_USER_ID)
    assert msg["status"] == "cancelled" and len(msg["content"]) > 0
    assert ctx.tasks.get(done["task_id"])["state"] == "cancelled"
    evs, _ = ask(ctx, "Diga apenas: ok", mode="instantaneo")  # slot liberado
    assert evs[-1]["status"] == "succeeded"


def test_conversation_context_is_used(ctx):
    evs, _ = ask(ctx, "Meu nome é Taíssa. Apenas confirme que entendeu.", mode="equilibrado", seed=2)
    sid = evs[0]["session_id"]
    evs2, text = ask(ctx, "Qual é o meu nome?", session_id=sid, mode="equilibrado", seed=2)
    assert "Taíssa" in text or "Taissa" in text, text


def test_crash_recovery_restarts_engine(ctx):
    ask(ctx, "oi", mode="instantaneo")
    eng = _engine(ctx)
    before = eng.crash_count
    eng.kill_for_test()
    evs, text = ask(ctx, "Responda somente: funcionando", mode="instantaneo")
    assert evs[-1]["status"] == "succeeded" and text.strip()
    assert eng.crash_count == before + 1


def test_engine_requires_its_private_key(ctx):
    import httpx

    ask(ctx, "oi", mode="instantaneo")
    port = _engine(ctx)._port
    r = httpx.post(f"http://127.0.0.1:{port}/v1/chat/completions", json={"messages": [{"role": "user",
                                                                                         "content": "x"}]})
    assert r.status_code == 401


def test_concurrent_requests_are_queued(ctx):
    results = []

    def worker(q):
        evs, _ = ask(ctx, q, mode="instantaneo")
        results.append(evs[-1]["status"])

    ths = [threading.Thread(target=worker, args=(f"Diga o número {i}",)) for i in range(2)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=180)
    assert results == ["succeeded", "succeeded"]


def test_gateway_sse_with_real_engine(ctx):
    from fastapi.testclient import TestClient

    from orakion.gateway.app import create_gateway

    c = TestClient(create_gateway(ctx, token="t"))
    with c.stream("POST", "/v1/chat", json={"message": "Diga olá.", "mode": "instantaneo"},
                  headers={"Authorization": "Bearer t"}) as r:
        kinds = [ln[7:] for ln in r.iter_lines() if ln.startswith("event: ")]
    assert kinds[0] == "task" and kinds[-1] == "done" and kinds.count("delta") >= 1


def test_audit_chain_intact_after_real_runs(ctx):
    assert ctx.audit.verify().ok
