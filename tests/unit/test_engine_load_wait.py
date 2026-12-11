"""Espera adaptativa da carga do modelo (ORA-2): progresso real em vez de tempo fixo."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from orakion.errors import EngineUnavailable
from orakion.inference.llamacpp import LlamaServerEngine

# Servidor falso: lê argumentos como o llama-server, "carrega" por N segundos e depois responde /health.
# busy=1 consome CPU durante a carga (há progresso); busy=0 dorme (processo travado, sem progresso).
SERVER = r'''
import http.server, sys, time
args = sys.argv[1:]
port = int(args[args.index("--port") + 1])
load_s = float(open(sys.argv[0] + ".load").read())
busy = open(sys.argv[0] + ".busy").read().strip() == "1"
end = time.time() + load_s
while time.time() < end:
    if busy:
        sum(i * i for i in range(20000))
    else:
        time.sleep(0.2)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a):
        pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
'''


def _fake(tmp_path: Path, load_s: float, busy: bool) -> Path:
    script = tmp_path / "server.py"
    script.write_text(SERVER)
    (tmp_path / "server.py.load").write_text(str(load_s))
    (tmp_path / "server.py.busy").write_text("1" if busy else "0")
    exe = tmp_path / "llama-server"
    exe.write_text(f"#!/bin/sh\nexec {sys.executable} {script} \"$@\"\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


@pytest.fixture
def model(tmp_path: Path) -> Path:
    m = tmp_path / "m.gguf"
    m.write_bytes(b"\0" * 1024)
    return m


@pytest.mark.skipif(sys.platform == "win32", reason="servidor falso em shell")
def test_slow_load_with_progress_succeeds_after_minimum(tmp_path: Path, model: Path):
    eng = LlamaServerEngine(_fake(tmp_path, 3.0, busy=True), threads=1, start_timeout_s=1.0, load_stall_s=2.0,
                            logs_dir=tmp_path / "logs")
    try:
        eng.load(str(model), "a" * 64)
        st = eng.load_state()
        assert st["phase"] == "ready" and st["fraction"] == 1.0
    finally:
        eng.unload()


@pytest.mark.skipif(sys.platform == "win32", reason="servidor falso em shell")
def test_stalled_load_fails_with_clear_message(tmp_path: Path, model: Path):
    eng = LlamaServerEngine(_fake(tmp_path, 30.0, busy=False), threads=1, start_timeout_s=1.0, load_stall_s=1.5,
                            logs_dir=tmp_path / "logs")
    with pytest.raises(EngineUnavailable, match="sem progresso"):
        eng.load(str(model), "b" * 64)
    assert eng.load_state()["phase"] == "failed"
    assert eng.loaded_model() is None


@pytest.mark.skipif(sys.platform == "win32", reason="servidor falso em shell")
def test_load_can_be_aborted(tmp_path: Path, model: Path):
    import threading

    eng = LlamaServerEngine(_fake(tmp_path, 30.0, busy=True), threads=1, start_timeout_s=60.0,
                            logs_dir=tmp_path / "logs")
    threading.Timer(1.0, eng.abort_load).start()
    with pytest.raises(EngineUnavailable, match="interrompida"):
        eng.load(str(model), "c" * 64)
    assert eng.loaded_model() is None


def test_failed_load_is_not_reported_as_resident():
    from orakion.inference.planner import LaunchPlan
    from orakion.inference.pool import ModelPool

    class Broken:
        def loaded_model(self):
            return None

        def load(self, *a, **k):
            raise EngineUnavailable("Motor sem progresso")

        def unload(self):
            pass

    pool = ModelPool(Broken, ram_budget_gib=64.0)
    plan = LaunchPlan(feasible=True, device="cpu", ctx_size=2048, kv_cache_type="f16", est_ram_gib=1.0)
    with pytest.raises(EngineUnavailable), pool.acquire("d" * 64, "/x.gguf", plan):
        pass
    assert pool.resident() == []
    assert pool.last_failure and "sem progresso" in pool.last_failure["error"]


def test_loading_text_formats_progress():
    from orakion.core.orchestrator import loading_text

    txt = loading_text("gpt-oss", {"fraction": 0.456, "elapsed_s": 80})
    assert txt == "Carregando o modelo gpt-oss… 45% · 1 min 20 s"
    assert loading_text("m", {"fraction": None, "elapsed_s": 5}) == "Carregando o modelo m… · 5 s"
