"""Capturas reais da interface ORAKION COMMAND com o ORAK em cada estado.

Renderiza a aplicação real (MainWindow) em Qt offscreen com QT_SCALE_FACTOR (padrão 2 = 200%) e salva PNGs.
Os estados são acionados pela mesma máquina de estados usada pelo Core, alimentada com a sequência de eventos
que o ChatWorker emite (task → route → reasoning/delta → done/error). Não há inferência nesta captura:
é uma integração simulada, declarada como tal no relatório.

Uso: python scripts/orak_capture.py SAIDA [--scale 2]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--scale", default="2")
args = ap.parse_args()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = args.scale
os.environ.setdefault("ORAKION_RAM_AVAILABLE_GIB", "32")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from orakion.app import create_app_context  # noqa: E402
from orakion.command import theme  # noqa: E402
from orakion.command.app import STYLE, MainWindow  # noqa: E402

out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setStyleSheet(STYLE)
ctx = create_app_context(Path(tempfile.mkdtemp(prefix="orak-cap-")))  # guarda offline ativa
win = MainWindow(ctx)
win.resize(1280, 800)
win.show()


def pump(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def look_at(widget, x, y, settle=900):
    gp = widget.mapToGlobal(QPoint(x, y))
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, QPointF(x, y), QPointF(gp),
                                               Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                               Qt.KeyboardModifier.NoModifier))
    pump(settle)


crops: list[tuple[str, QPixmap]] = []


def shot(name: str, label: str, crop: bool = True) -> None:
    pump(120)
    win.grab().save(str(out / f"{name}.png"))
    if crop and win.orak.isVisible():
        crops.append((label, win.orak.grab()))
    print("ok", name, win.orak.state.value)


pump(300)
view = win.chat_page.view.viewport()
ev = win.orak_machine.on_core_event

look_at(view, view.width() // 2, 120)
shot("01-idle", "IDLE")
look_at(win.nav.viewport(), 60, 80)
shot("02-idle-olhando-navegacao", "IDLE · olhar à esquerda", crop=True)
win.open_help()
shot("03-guiding-ajuda", "GUIDING")
lst = win.help_panel.list
row = next(i for i in range(lst.count()) if lst.item(i).data(Qt.ItemDataRole.UserRole).id == "cancelar")
lst.setCurrentRow(row)
win.help_panel.btn_show.click()
shot("04-guiding-destaque", "GUIDING · destaque", crop=False)
win.help_panel.close_panel()
win.overlay.clear()
look_at(view, view.width() // 2, 200)
ev({"type": "task", "task_id": "cap"})
ev({"type": "route", "task_id": "cap", "model": "—"})
shot("05-observing", "OBSERVING")
ev({"type": "reasoning", "task_id": "cap", "chars": 120})
shot("06-processing", "PROCESSING")
ev({"type": "done", "task_id": "cap", "status": "succeeded"})
pump(250)
shot("07-success", "SUCCESS")
pump(1800)
ev({"type": "task", "task_id": "cap2"})
ev({"type": "error", "task_id": "cap2", "code": "ORK_NO_MODEL", "message": "nenhum modelo"})
win.offer_suggestion("ORK_NO_MODEL")
shot("08-warning-sugestao", "WARNING")
win.orak_machine.acknowledge()
win.orak.set_suggestion(None)
win.apply_ui(orak_collapsed=True)
look_at(view, 40, 40)
shot("09-recolhido", "Recolhido")
win.apply_ui(orak_collapsed=False)
win.show_page("models")
pump(200)
shot("10-pagina-modelos", "IDLE · Modelos", crop=False)
win.show_page("settings")
win.apply_ui(orak_enabled=False)
shot("11-desativado", "DISABLED", crop=False)
win.apply_ui(orak_enabled=True)
win.show_page("chat")

# prancha: recortes do ORAK (escala real × 3) lado a lado
dpr = win.devicePixelRatioF()
cell_w, cell_h, pad = 300, 380, 24
sheet = QPixmap(int(cell_w * len(crops) + pad * (len(crops) + 1)), cell_h + 60)
sheet.fill(QColor(theme.NAVY))
p = QPainter(sheet)
p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
f = QFont()
f.setPixelSize(16)
f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
p.setFont(f)
for i, (label, pm) in enumerate(crops):
    x = pad + i * (cell_w + pad)
    w, h = pm.width() / dpr, pm.height() / dpr
    k = min((cell_w - 20) / w, (cell_h - 20) / h, 3.0)
    p.drawPixmap(QRectF(x + (cell_w - w * k) / 2, 20 + (cell_h - 20 - h * k), w * k, h * k), pm,
                 QRectF(0, 0, pm.width(), pm.height()))
    p.setPen(QColor(theme.IVORY))
    p.drawText(QRectF(x, cell_h + 14, cell_w, 30), Qt.AlignmentFlag.AlignCenter, label)
p.end()
sheet.save(str(out / "00-prancha-estados.png"))
print("frames desenhados:", win.orak.frames)
win.close()
