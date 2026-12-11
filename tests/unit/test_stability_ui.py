"""Ciclo 1 de estabilidade: estado do motor na barra (ORA-5), exportação com métricas (ORA-9),
registro de falhas (ORA-4) e proteção de memória do modelo de busca (ORA-3)."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # CI sem tela: janelas Qt só fora da tela
pytest.importorskip("PySide6")

from orakion import crashlog  # noqa: E402
from orakion.command.app import engine_status, export_metrics_line  # noqa: E402


class Pool:
    def __init__(self, loading=None, failure=None):
        self._loading = loading
        self.last_failure = failure

    def loading(self):
        return self._loading


def test_status_ready_loading_failed_absent_and_no_model():
    ok = {"engine": "llama.cpp", "version": "version: 1", "resident": [{"sha256": "a"}]}
    assert engine_status(ok, Pool(), 3)[0] == "● Pronto"
    assert engine_status(ok, Pool(loading={"fraction": 0.42, "elapsed_s": 70}), 3)[0] == "● Carregando 42%"
    failed = {**ok, "resident": []}
    lbl, _, tip = engine_status(failed, Pool(failure={"error": "Motor sem progresso há 120s"}), 3)
    assert lbl == "● Falhou" and "sem progresso" in tip
    assert engine_status({**ok, "version": "indisponível (DLL não encontrada)"}, Pool(), 3)[0] == "● Motor ausente"
    assert engine_status({**ok, "resident": []}, Pool(), 0)[0] == "● Sem modelo"


def test_export_line_has_model_speed_and_time():
    m = {"role": "assistant", "status": "complete", "metrics": {
        "model_name": "gpt-oss-20b", "mode": "equilibrado", "tokens_per_s": 4.2, "completion_tokens": 300,
        "total_ms": 71400.0, "ttft_ms": 12000.0}}
    line = export_metrics_line(m)
    assert "gpt-oss-20b" in line and "4.2 tok/s" in line and "71.4 s" in line and "12.0 s" in line
    assert export_metrics_line({"role": "user", "content": "oi"}) == ""


def test_crash_marker_and_thread_exception_are_recorded(tmp_path: Path):
    logs = tmp_path / "logs"
    old_hook, old_thook = sys.excepthook, threading.excepthook
    try:
        assert crashlog.install(logs) is None  # primeira sessão: nada a avisar
        t = threading.Thread(target=lambda: 1 / 0, name="teste")
        t.start()
        t.join()
        crashes = list(logs.glob("crash-*.log"))
        assert crashes and "ZeroDivisionError" in crashes[0].read_text(encoding="utf-8")
        # sessão terminou sem clean_exit: a próxima abertura avisa
        prev = crashlog.previous_session_crashed(logs)
        assert prev and prev["crash_log"]
        crashlog.clean_exit(logs)
        assert crashlog.previous_session_crashed(logs) is None
    finally:
        sys.excepthook, threading.excepthook = old_hook, old_thook
        import faulthandler

        faulthandler.disable()


def test_embedding_server_refuses_to_start_without_free_memory(tmp_path: Path, monkeypatch):
    import psutil

    from orakion.knowledge.embed import EmbeddingService

    model = tmp_path / "emb.gguf"
    model.write_bytes(b"\0" * 2048)

    class VM:
        available = 1024  # praticamente sem RAM livre

    monkeypatch.setattr(psutil, "virtual_memory", lambda: VM())
    svc = EmbeddingService(tmp_path / "llama-server", model, "e" * 64)
    with pytest.raises(MemoryError, match="memória insuficiente"):
        svc.embed(["texto"])


def test_enter_sends_and_shift_enter_breaks_line():
    from PySide6.QtCore import Qt

    from orakion.command.app import is_send_key

    none = Qt.KeyboardModifier.NoModifier
    assert is_send_key(Qt.Key.Key_Return, none)
    assert is_send_key(Qt.Key.Key_Enter, none)
    assert is_send_key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert not is_send_key(Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert not is_send_key(Qt.Key.Key_A, none)


def test_warm_up_loads_the_conversation_model_before_the_window(ctx_factory):
    from tests.conftest import ScriptedEngine

    eng = ScriptedEngine()
    ctx = ctx_factory(engine=eng)
    r = ctx.chat.warm_up()
    assert r["status"] == "ready" and eng.loaded is not None
    empty = ctx_factory(engine=ScriptedEngine(), with_model=False)
    assert empty.chat.warm_up()["status"] in ("no_model", "ready")


def test_splash_is_only_a_small_orak_without_background():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from orakion.command.splash import ORAK_HEIGHT, SplashScreen

    app = QApplication.instance() or QApplication([])
    sp = SplashScreen(progress=lambda: 0.5)
    sp.show_centered()
    app.processEvents()
    assert sp.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert sp.height() <= ORAK_HEIGHT + 10 and sp.width() < 220  # pequeno, só o ORAK
    assert "50%" in sp.orak.toolTip()
    sp.stop()
    app.processEvents()
