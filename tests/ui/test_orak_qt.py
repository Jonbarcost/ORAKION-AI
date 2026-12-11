"""ORAK na interface real (Qt offscreen). Requer PySide6; pulado quando ausente (o CI padrão não instala Qt).

Integração simulada: eventos de mouse são sintetizados com QMouseEvent; a prova com cursor real (Xvfb) está em
scripts/orak_demo_video.py e no relatório.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget  # noqa: E402

from orakion.command.orak.gaze import MAX_DX, MAX_DY  # noqa: E402
from orakion.command.orak.state import OrakState  # noqa: E402
from orakion.command.orak.widget import OrakWidget  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    from orakion.command.app import STYLE

    app.setStyleSheet(STYLE)
    return app


def pump(app, ms=300):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def move(widget: QWidget, x: int, y: int):
    gp = widget.mapToGlobal(QPoint(x, y))
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(x, y), QPointF(gp), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("ORAKION_RAM_AVAILABLE_GIB", "32")
    from orakion.app import create_app_context
    from orakion.command.app import MainWindow

    ctx = create_app_context(tmp_path / "home", install_guard=False)
    w = MainWindow(ctx)
    w.resize(1280, 800)
    w.show()
    pump(qapp, 150)
    yield w
    w.close()
    pump(qapp, 50)


def _rect_in(w: QWidget, host: QWidget):
    tl = w.mapTo(host, QPoint(0, 0))
    return tl.x(), tl.y(), tl.x() + w.width(), tl.y() + w.height()


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# ------------------------------------------------------------------ posicionamento
def test_orak_is_small_bottom_right_and_never_overlaps_controls(qapp, win):
    o = win.orak
    assert 64 <= o.height() - 6 <= 112 and o.isVisible()
    for size in ((1280, 800), (960, 640), (1600, 1000)):
        win.resize(*size)
        pump(qapp, 120)
        central = win.centralWidget()
        r = _rect_in(o, central)
        assert r[2] > central.width() * 0.75 and r[3] > central.height() * 0.75  # canto inferior direito
        page = win.chat_page
        for name in ("input", "mode", "cancel", "primary", "meta"):
            c = page.findChild(QWidget, name)
            assert not _overlap(r, _rect_in(c, central)), name
        assert not _overlap(r, _rect_in(page.view, central))


def test_orak_follows_page_and_stays_in_each_slot(qapp, win):
    for key in ("history", "models", "memory", "knowledge", "infra", "settings", "chat"):
        win.show_page(key)
        pump(qapp, 60)
        assert win.orak.parentWidget() is win.pages[key].orak_slot, key
        assert win.orak.isVisible()


# ------------------------------------------------------------------ olhar
def test_gaze_tracks_cursor_in_every_region_of_the_window(qapp, win):
    o = win.orak
    fc = o.mapTo(win, o.face_center().toPoint())
    view = win.chat_page.view.viewport()
    targets = {
        "conversa-topo-esq": (view, 20, 20),
        "navegacao": (win.nav.viewport(), 40, 300),
        "campo": (win.chat_page.input, 30, 10),
        "barra-status": (win.statusBar(), 600, 5),
    }
    for name, (w, x, y) in targets.items():
        move(w, x, y)
        pump(qapp, 900)
        p = w.mapTo(win, QPoint(x, y))
        lx, ly = o._look
        assert (lx / MAX_DX) ** 2 + (ly / MAX_DY) ** 2 <= 1.0 + 1e-6, name
        if abs(p.x() - fc.x()) > 60:
            assert (lx > 0) == (p.x() > fc.x()) and abs(lx) > 1.0, name
        if abs(p.y() - fc.y()) > 60:
            assert (ly > 0) == (p.y() > fc.y()), name


def test_gaze_is_smooth_not_instant(qapp, win):
    o = win.orak
    o._look = o._target = (0.0, 0.0)
    move(win.chat_page.view.viewport(), 10, 10)
    pump(qapp, 40)
    first = abs(o._look[0]) + abs(o._look[1])
    pump(qapp, 900)
    settled = abs(o._look[0]) + abs(o._look[1])
    assert 0 <= first < settled * 0.8


def test_gaze_returns_to_center_on_leave_and_deactivate(qapp, win):
    o = win.orak
    move(win.chat_page.view.viewport(), 10, 10)
    pump(qapp, 600)
    assert o._target != (0.0, 0.0)
    QApplication.sendEvent(win, QEvent(QEvent.Type.Leave))
    pump(qapp, 900)
    assert o._target == (0.0, 0.0) and abs(o._look[0]) < 0.3
    move(win.chat_page.view.viewport(), 10, 10)
    QApplication.sendEvent(win, QEvent(QEvent.Type.WindowDeactivate))
    assert o._target == (0.0, 0.0)


def test_disabled_and_hidden_stop_tracking_and_timer(qapp, win):
    o = win.orak
    win.apply_ui(orak_enabled=False)
    pump(qapp, 60)
    assert not o.isVisible() and not o._timer.isActive() and o.state == OrakState.DISABLED
    move(win.chat_page.view.viewport(), 10, 10)
    pump(qapp, 60)
    assert o._target == (0.0, 0.0)
    frames = o.frames
    pump(qapp, 300)
    assert o.frames == frames  # nenhum quadro desenhado oculto
    win.apply_ui(orak_enabled=True)
    pump(qapp, 60)
    assert o.isVisible() and o._timer.isActive() and o.state == OrakState.IDLE


def test_reduced_motion_settles_then_stops(qapp, win):
    o = win.orak
    win.apply_ui(orak_reduced_motion=True)
    o._kick()
    move(win.chat_page.view.viewport(), 10, 10)
    pump(qapp, 60)
    assert o._timer.isActive()  # acomodando o olhar
    pump(qapp, 2500)
    assert not o._timer.isActive()  # parado: sem flutuação nem piscada
    win.apply_ui(orak_reduced_motion=False)


def test_event_filter_never_consumes_clicks_or_typing(qapp):
    host = QWidget()
    lay = QVBoxLayout(host)
    btn = QPushButton("ok")
    lay.addWidget(btn)
    o = OrakWidget()
    lay.addWidget(o)
    host.show()
    pump(qapp, 80)
    clicks = []
    btn.clicked.connect(lambda: clicks.append(1))
    c = QPointF(5, 5)
    for t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        QApplication.sendEvent(btn, QMouseEvent(t, c, QPointF(btn.mapToGlobal(QPoint(5, 5))),
                                                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                                Qt.KeyboardModifier.NoModifier))
    assert clicks == [1]
    ev = QMouseEvent(QEvent.Type.MouseMove, c, QPointF(btn.mapToGlobal(QPoint(5, 5))), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    assert o.eventFilter(btn, ev) is False
    host.close()


def test_multiple_windows_are_isolated(qapp):
    a, b = QWidget(), QWidget()
    for w in (a, b):
        QVBoxLayout(w)
        w.resize(500, 400)
    oa, ob = OrakWidget(), OrakWidget()
    a.layout().addWidget(oa)
    b.layout().addWidget(ob)
    a.show()
    b.show()
    pump(qapp, 80)
    move(a, 5, 5)
    pump(qapp, 400)
    assert oa._target != (0.0, 0.0)
    assert ob._target == (0.0, 0.0)  # janela B ignora o mouse da janela A
    a.close()
    b.close()


# ------------------------------------------------------------------ interação e ajuda
def test_click_and_keyboard_open_contextual_help_and_guiding(qapp, win):
    o = win.orak
    QApplication.sendEvent(o, QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(10, 10), QPointF(o.mapToGlobal(
        QPoint(10, 10))), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    pump(qapp, 50)
    assert win.help_panel.isVisible() and o.state == OrakState.GUIDING
    titles = [win.help_panel.list.item(i).text() for i in range(win.help_panel.list.count())]
    assert any("Planejado" in t for t in titles)
    win.help_panel.close_panel()
    assert o.state == OrakState.IDLE
    o.setFocus()
    QApplication.sendEvent(o, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
    pump(qapp, 50)
    assert win.help_panel.isVisible()
    QTest.keyClick(win.help_panel.list, Qt.Key.Key_Escape)  # foco real na lista de tópicos
    pump(qapp, 30)
    assert not win.help_panel.isVisible()
    assert o.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert o.accessibleName() and "Clique" in o.toolTip()


def test_help_highlights_only_on_explicit_click_and_navigates(qapp, win):
    win.open_help()
    pump(qapp, 30)
    assert not win.overlay.isVisible()  # abrir ajuda não destaca nada sozinho
    lst = win.help_panel.list
    row = next(i for i in range(lst.count()) if "Cancelar" in lst.item(i).text())
    lst.setCurrentRow(row)
    win.help_panel.btn_show.click()
    pump(qapp, 30)
    assert win.overlay.isVisible()
    row = next(i for i in range(lst.count())
               if lst.item(i).data(Qt.ItemDataRole.UserRole).page not in (None, "chat"))
    dest = lst.item(row).data(Qt.ItemDataRole.UserRole).page
    lst.setCurrentRow(row)
    assert win.current_page_key() == "chat"  # selecionar um tópico não navega
    win.help_panel.btn_go.click()
    pump(qapp, 30)
    assert win.current_page_key() == dest
    win.help_panel.close_panel()


def test_core_error_offers_suggestion_without_popup(qapp, win):
    page = win.chat_page
    page.messages.append({"role": "assistant", "content": "", "status": "streaming"})  # como em send()
    page.on_event({"type": "task", "task_id": "t9", "session_id": page.session_id})
    page.on_event({"type": "error", "task_id": "t9", "code": "ORK_NO_MODEL", "message": "sem modelo"})
    pump(qapp, 30)
    assert win.orak.state == OrakState.WARNING
    assert win.orak.suggestion and not win.help_panel.isVisible()  # só indicador, nunca balão automático
    win.open_help()
    assert win.help_panel._topic.id == "modelos"
    win.help_panel.close_panel()
    win.apply_ui(orak_suggestions_muted=True)
    win.offer_suggestion("ORK_NO_MODEL")
    assert win.orak.suggestion is None
    win.apply_ui(orak_suggestions_muted=False)


def test_all_states_render_at_multiple_device_pixel_ratios(qapp):
    from PySide6.QtGui import QPixmap

    o = OrakWidget(height=88)
    o.show()
    for state_events in ([], [{"type": "task", "task_id": "x"}], [{"type": "delta", "task_id": "x"}]):
        for e in state_events:
            o.machine.on_core_event(e)
        for dpr in (1.0, 1.5, 2.0):
            pm = QPixmap(round(o.width() * dpr), round(o.height() * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            o.render(pm)
            img = pm.toImage()
            opaque = sum(1 for y in range(0, img.height(), 4) for x in range(0, img.width(), 4)
                         if img.pixelColor(x, y).alpha() > 0)
            assert opaque > 50, (state_events, dpr)
    o.close()


@pytest.mark.parametrize("scale", ["1", "1.5", "2"])
def test_real_scale_factor_process(scale, tmp_path):
    """DPI 100/150/200% num processo separado com QT_SCALE_FACTOR real."""
    code = r"""
import json, os, sys, time
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QTextEdit
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from orakion.command.orak.widget import OrakWidget
app = QApplication([])
w = QWidget(); lay = QVBoxLayout(w); t = QTextEdit(); lay.addWidget(t); o = OrakWidget(); lay.addWidget(o)
w.resize(600, 500); w.show()
def pump(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.005)
pump(100)
gp = t.viewport().mapToGlobal(QPoint(5, 5))
QApplication.sendEvent(t.viewport(), QMouseEvent(QEvent.Type.MouseMove, QPointF(5, 5), QPointF(gp),
    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
pump(900)
print(json.dumps({"dpr": o.devicePixelRatioF(), "look": o._look, "h": o.height(), "cache": len(o._cache)}))
"""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale,
               PYTHONPATH=str(ROOT / "src"), ORAKION_HOME=str(tmp_path))
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert abs(r["dpr"] - float(scale)) < 0.01
    lx, ly = r["look"]
    assert ly < -1 and lx <= 0 and (lx / MAX_DX) ** 2 + (ly / MAX_DY) ** 2 <= 1.0 + 1e-6
    assert r["h"] == 94  # altura lógica não muda com o DPI


# ------------------------------------------------------------------ privacidade
def test_no_global_input_hooks_or_cursor_logging_in_product_code():
    src = ROOT / "src" / "orakion"
    forbidden = re.compile(r"QCursor\.pos|pynput|SetWindowsHookEx|XGrabPointer|grabMouse|keyboard\.hook|"
                           r"mouse\.hook|GetCursorPos")
    hits = [p for p in src.rglob("*.py") if forbidden.search(p.read_text(encoding="utf-8"))]
    assert hits == []
    orak = (src / "command" / "orak").glob("*.py")
    for p in orak:
        text = p.read_text(encoding="utf-8")
        assert "import logging" not in text and ".audit(" not in text and "print(" not in text, p


# ------------------------------------------------------------------ gesto de apontar
def test_guiding_raises_pointing_gesture_toward_target_and_lowers(qapp, win):
    o = win.orak
    win.open_help()
    pump(qapp, 700)
    assert o.state == OrakState.GUIDING and o.pose.progress == 1.0 and o.pose.side == "esq"
    lst = win.help_panel.list
    ids = [lst.item(i).data(Qt.ItemDataRole.UserRole).id for i in range(lst.count())]
    lst.setCurrentRow(ids.index("cancelar"))
    win.help_panel.btn_show.click()  # destaca "Cancelar" (à esquerda e na mesma altura do ORAK)
    pump(qapp, 600)
    assert o.pose.goal_elev < 12  # mira mais baixa que a do painel (acima)
    win.help_panel.close_panel()
    pump(qapp, 600)
    assert o.state == OrakState.IDLE and o.pose.progress == 0.0
    assert not o.pose.animating


def test_pointing_gesture_starts_seamless_with_the_approved_art(qapp):
    from PySide6.QtGui import QImage

    o = OrakWidget(height=100, reduced_motion=True)
    o.show()
    pump(qapp, 50)

    def grab():
        img = o.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        return bytes(img.constBits())

    rest = grab()
    o.pose.progress = 1e-9  # caminho de pose ativo, ângulo ~0: deve coincidir com a arte original
    o.pose.side = "esq"
    o.update()
    pump(qapp, 30)
    started = grab()
    diff = max(abs(a - b) for a, b in zip(rest, started, strict=True))
    assert diff <= 2, diff  # transição cruzada: o gesto começa exatamente na arte aprovada
    o.close()


def test_reduced_motion_and_collapsed_pose_behaviour(qapp, win):
    o = win.orak
    win.apply_ui(orak_reduced_motion=True)
    win.open_help()
    pump(qapp, 80)
    assert o.pose.progress == 1.0  # sem animação: pose aparece já pronta
    win.help_panel.close_panel()
    pump(qapp, 80)
    assert o.pose.progress == 0.0
    win.apply_ui(orak_reduced_motion=False, orak_collapsed=True)
    win.open_help()
    pump(qapp, 600)
    assert o.pose.progress == 0.0  # recolhido: só a cabeça, sem gesto
    win.help_panel.close_panel()
    win.apply_ui(orak_collapsed=False)


# ------------------------------------------------------------------ logo oficial
def test_official_logo_is_used_in_sidebar_welcome_and_icon(qapp, win):
    from orakion.command import brand

    for name in (brand.SYMBOL, brand.WORDMARK, brand.LOGO):
        assert brand.renderer(name).isValid()
    logo = win.findChild(QWidget, "brand_logo")
    assert logo is not None and logo.isVisible() and logo.accessibleName() == "Logo ORAKION"
    assert not win.windowIcon().isNull()
    html = win.chat_page.view.toHtml()
    assert "Inteligência local" not in html and "Enter" not in html  # tela inicial limpa (ADR-0017)
    page = win.chat_page
    img0 = page.grab().toImage()
    c = page.view.geometry().center()
    # marca d'água: o ponto vermelho do símbolo, em baixa opacidade, no centro da área da conversa
    assert img0.pixelColor(c.x(), c.y() - 4).red() > img0.pixelColor(page.view.geometry().left() + 8,
                                                                      page.view.geometry().top() + 8).red() + 6
    pm = brand.pixmap(brand.SYMBOL, 64, dpr=2.0)
    img = pm.toImage()
    assert img.width() == 128 and img.pixelColor(42, 86).alpha() == 0  # interior vazado do anel
    assert img.pixelColor(64, 64).red() > 200  # ponto vermelho (deslocado para cima e à direita)


def test_long_task_makes_orak_discreet_and_stops_animation(qapp, win, monkeypatch):
    import orakion.command.orak.widget as w

    o = win.orak
    monkeypatch.setattr(w, "LONG_TASK_S", 0.2)
    win.orak_machine.on_core_event({"type": "task", "task_id": "long"})
    win.orak_machine.on_core_event({"type": "delta", "task_id": "long", "text": "a"})
    assert o.state == OrakState.PROCESSING and not o.long_task
    pump(qapp, 400)
    o._kick()  # noqa: SLF001 - recalcula a taxa de quadros após o limite
    assert o.long_task and o._wanted_fps() in (0, 60)  # noqa: SLF001 - parado (60 só se o olhar ainda acomoda)
    win.orak_machine.on_core_event({"type": "done", "task_id": "long", "status": "succeeded"})
    assert not o.long_task


def test_dialog_closes_immediately_with_exit_ghost_and_adapts_position(qapp, win):
    win.open_help()
    pump(qapp, 250)
    hp = win.help_panel
    assert hp.isVisible() and hp.btn_show.objectName() == "orakPrimary"
    assert hp.geometry().bottom() <= hp.parentWidget().height()  # dentro da janela
    assert not hp.list.isVisible()  # conteúdo progressivo: lista só sob demanda
    hp.more.click()
    assert hp.list.isVisible() and hp.mute.isVisible()
    hp.close_panel()
    assert not hp.isVisible()  # estado lógico fechado na hora; só a imagem desvanece
    pump(qapp, 200)
