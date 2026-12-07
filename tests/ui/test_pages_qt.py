"""Páginas Memória e Conhecimento (M-0003) na interface real (Qt offscreen); pulado sem PySide6."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from orakion.storage.db import LOCAL_USER_ID  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def pump(app, ms=200):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("ORAKION_RAM_AVAILABLE_GIB", "32")
    from orakion.app import create_app_context
    from orakion.command.app import MainWindow

    w = MainWindow(create_app_context(tmp_path / "home", install_guard=False))
    w.resize(1280, 800)
    w.show()
    pump(qapp, 100)
    yield w
    w.close()
    pump(qapp, 50)


def test_memory_page_teach_filter_pending_and_curation(qapp, win, monkeypatch):
    page = win.memory_page
    page.show()
    page.input.setText("Prefiro respostas em tópicos.")
    page.add()
    assert page.list.count() == 1
    win.ctx.memory.propose(LOCAL_USER_ID, "O servidor de backup fica na sala 3.")
    page.refresh()
    assert page.list.count() == 1  # propostas não entram nas ativas
    assert "pendente" in page.summary.text()
    page.status.setCurrentIndex(page.status.findData("pending"))
    assert page.list.count() == 1
    page.list.setCurrentRow(0)
    assert not page.buttons["approve"].isHidden()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    page.approve()
    assert page.list.count() == 0
    page.status.setCurrentIndex(page.status.findData("active"))
    assert page.list.count() == 2
    page.find.setText("backup")
    assert page.list.count() == 1
    page.type.setCurrentIndex(page.type.findData("pessoal"))
    assert page.list.count() == 0


def test_knowledge_page_ingests_in_background_and_shows_method(qapp, win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    page = win.knowledge_page
    page.show()
    f = tmp_path / "manual.md"
    f.write_text("# Bomba\n\nA pressão máxima da bomba B-12 é 6 bar.\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: ([str(f)], ""))
    page.add()
    end = time.monotonic() + 10
    while page._busy and time.monotonic() < end:
        pump(qapp, 50)
    assert page.list.count() == 1
    assert "Indexados: 1" in page.state.text()
    page.search.setText("pressão máxima bomba")
    page.run_search()
    text = page.results.toPlainText()
    assert "B-12" in text and "encontrado por" in text


def test_first_run_dialog_shows_real_steps_and_failure_options(qapp, tmp_path):
    from orakion.command.firstrun_dialog import FirstRunDialog
    from orakion.setup.firstrun import FirstRunResult

    def runner(on_step):
        on_step("hardware", "ok", "4 núcleos | RAM 16 GiB")
        on_step("parametros", "ok", "threads=4")
        on_step("motor", "falha", "motor llama.cpp não encontrado")
        return FirstRunResult(done=False, steps=[{"step": "motor", "status": "falha",
                                                  "detail": "motor llama.cpp não encontrado"}])

    dlg = FirstRunDialog(tmp_path, runner=runner, reduced_motion=True)
    dlg.show()
    end = time.monotonic() + 5
    while not dlg.retry.isVisible() and time.monotonic() < end:
        pump(qapp, 50)
    assert dlg.retry.isVisible() and dlg.skip.isVisible() and not dlg.go.isVisible()
    assert dlg.items["hardware"].text().startswith("✓")
    assert dlg.items["motor"].text().startswith("✕")
    assert "motor llama.cpp" in dlg.say.text()

    def ok_runner(on_step):
        on_step("hardware", "ok", "x")
        return FirstRunResult(done=True, steps=[{"step": "hardware", "status": "ok", "detail": "x"}])

    dlg._runner = ok_runner
    dlg.start()
    end = time.monotonic() + 5
    while not dlg.go.isVisible() and time.monotonic() < end:
        pump(qapp, 50)
    assert dlg.go.isVisible() and "Tudo pronto" in dlg.say.text()
    dlg.close()
