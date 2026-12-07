import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orakion.gateway.app import create_gateway

SPEC = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"
H = {"Authorization": "Bearer tok"}


@pytest.fixture
def c(ctx_factory):
    return TestClient(create_gateway(ctx_factory(), token="tok"))


def test_openapi_matches_committed_contract(c):
    """O contrato versionado em docs/api/openapi.json deve refletir a implementação.

    Regenerar com: python scripts/export_openapi.py
    """
    live = c.get("/openapi.json").json()
    assert SPEC.is_file(), "docs/api/openapi.json ausente"
    assert json.loads(SPEC.read_text(encoding="utf-8")) == live


def test_chat_non_streaming_contract(c):
    r = c.post("/v1/chat", json={"message": "oi", "stream": False, "mode": "instantaneo"},
               headers={**H, "X-Correlation-ID": "cor_teste"})
    assert r.status_code == 200 and r.headers["X-Correlation-ID"] == "cor_teste"
    body = r.json()
    assert set(body) >= {"session_id", "task_id", "content", "status", "message_id", "metrics"}
    assert body["status"] == "succeeded" and body["content"] == "Olá, mundo."
    t = c.get(f"/v1/tasks/{body['task_id']}", headers=H).json()
    assert t["state"] == "succeeded" and t["correlation_id"] == "cor_teste"


def test_chat_sse_contract(c):
    with c.stream("POST", "/v1/chat", json={"message": "oi"}, headers=H) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        events = [ln[7:] for ln in r.iter_lines() if ln.startswith("event: ")]
    assert events[0] == "task" and events[-1] == "done" and "delta" in events


def test_error_shape_is_stable(c):
    r = c.post("/v1/chat", json={"message": "oi", "mode": "operacional"}, headers=H)
    assert r.status_code == 501
    err = r.json()["error"]
    assert set(err) == {"code", "message", "correlation_id", "detail"} and err["code"] == "ORK_NOT_IMPLEMENTED"
    r = c.get("/v1/sessions/ses_inexistente/messages", headers=H)
    assert r.status_code == 404 and r.json()["error"]["code"] == "ORK_NOT_FOUND"


def test_sessions_pagination(c):
    for i in range(3):
        c.post("/v1/sessions", json={"title": f"s{i}"}, headers=H)
    p = c.get("/v1/sessions?limit=2", headers=H).json()
    assert len(p["data"]) == 2 and p["next_offset"] == 2
    p2 = c.get("/v1/sessions?limit=2&offset=2", headers=H).json()
    assert len(p2["data"]) == 1 and p2["next_offset"] is None


def test_health_and_audit(c):
    h = c.get("/v1/system/health", headers=H).json()
    assert {x["name"] for x in h["checks"]} >= {"database", "audit_chain", "engine", "model"}
    a = c.get("/v1/audit", headers=H).json()
    assert a["chain_ok"] is True
