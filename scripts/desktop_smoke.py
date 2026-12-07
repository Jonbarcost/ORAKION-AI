"""Smoke test real do ORAKION COMMAND: abre a janela (offscreen), envia uma mensagem ao motor real,
aguarda a conclusão e salva uma captura de tela. Uso: python scripts/desktop_smoke.py SAIDA.png "pergunta"
"""

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from orakion.app import create_app_context  # noqa: E402
from orakion.command.app import STYLE, MainWindow  # noqa: E402

out = sys.argv[1]
question = sys.argv[2] if len(sys.argv) > 2 else "Explique em três tópicos o que é um modelo de linguagem local."
app = QApplication([])
app.setStyleSheet(STYLE)
ctx = create_app_context()
win = MainWindow(ctx)
win.resize(1280, 800)
win.show()
page = win.chat_page
page.input.setPlainText(question)
start = time.time()
result = {}


def tick():
    if page.token is None and page.messages and page.messages[-1]["status"] != "streaming":
        result["status"] = page.messages[-1]["status"]
        page.render()
        QTimer.singleShot(300, finish)
        return
    if time.time() - start > 300:
        result["status"] = "timeout"
        finish()
        return
    QTimer.singleShot(200, tick)


def finish():
    win.grab().save(out)
    print(f"status={result.get('status')} meta={page.meta.text()!r} screenshot={out}")
    win.close()
    app.quit()


QTimer.singleShot(100, page.send)
QTimer.singleShot(500, tick)
app.exec()
sys.exit(0 if result.get("status") == "complete" else 1)
