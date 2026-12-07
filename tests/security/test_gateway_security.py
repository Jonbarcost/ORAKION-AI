import pytest
from fastapi.testclient import TestClient

from orakion.gateway.app import create_gateway


@pytest.fixture
def client(ctx_factory):
    ctx = ctx_factory()
    return TestClient(create_gateway(ctx, token="tok-123")), ctx


def test_requires_token(client):
    c, _ = client
    r = c.get("/v1/models")
    assert r.status_code == 401 and r.json()["error"]["code"] == "ORK_UNAUTHORIZED"
    assert c.get("/v1/models", headers={"Authorization": "Bearer errado"}).status_code == 401
    assert c.get("/v1/models", headers={"Authorization": "Bearer tok-123"}).status_code == 200


def test_rejects_foreign_host_header(client):
    c, _ = client
    r = c.get("/v1/models", headers={"Authorization": "Bearer tok-123", "Host": "attacker.example:8765"})
    assert r.status_code == 421 and r.json()["error"]["code"] == "ORK_HOST_REJECTED"
    r = c.get("/v1/models", headers={"Authorization": "Bearer tok-123", "Host": "127.0.0.1:8765"})
    assert r.status_code == 200


def test_planned_endpoints_do_not_pretend(client):
    c, _ = client
    h = {"Authorization": "Bearer tok-123"}
    for method, path in (("post", "/v1/tools/execute"), ("get", "/v1/agents"), ("post", "/v1/automations"),
                         ("get", "/v1/integrations")):
        r = getattr(c, method)(path, headers=h)
        assert r.status_code == 501 and r.json()["error"]["code"] == "ORK_NOT_IMPLEMENTED"
    assert c.post("/v1/tools/execute").status_code == 401  # mesmo planejados exigem autenticação


def test_token_file_permissions(home):
    import os
    import stat
    import sys

    from orakion.guardian.auth import load_or_create_token, token_path

    tok = load_or_create_token(home / "secrets")
    assert len(tok) >= 32
    if sys.platform == "win32":
        import subprocess

        acl = subprocess.run(["icacls", str(token_path(home / "secrets"))], capture_output=True, text=True).stdout
        assert os.environ["USERNAME"].lower() in acl.lower()
        for broad in ("Everyone", "BUILTIN\\Users", "Authenticated Users", "Todos", "Usuários"):
            assert broad.lower() not in acl.lower(), acl
    else:
        mode = stat.S_IMODE(os.stat(token_path(home / "secrets")).st_mode)
        assert mode == 0o600
    assert load_or_create_token(home / "secrets") == tok


def test_serve_refuses_non_loopback(home, capsys):
    from orakion.cli.main import main

    assert main(["serve", "--host", "0.0.0.0"]) == 2
