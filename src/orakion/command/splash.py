"""Preparação ao abrir (pedido do proprietário, 2026-12-11): só o ORAK, pequeno, sobre a área de trabalho.

Sem fundo e sem texto: uma janela transparente e sem moldura com o ORAK em cenas seguidas (gira, olha para cima,
cochila, brinca, muda de fisionomia). Enquanto isso o modelo de conversa é carregado na memória; quando o ORAKION
fica pronto, o ORAK some e a janela principal abre sozinha. A porcentagem da carga fica na dica do ORAK.
A arte não é redesenhada: é o mesmo widget da interface.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from orakion.command.orak.idle import IdleDirector
from orakion.command.orak.widget import OrakWidget

ORAK_HEIGHT = 170


class SplashScreen(QWidget):
    def __init__(self, progress=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setWindowTitle("ORAKION AI")
        self.progress = progress or (lambda: None)  # função que devolve a fração carregada (0..1) ou None
        self.orak = OrakWidget(height=112, parent=self)
        self.orak.set_height(ORAK_HEIGHT, max_h=ORAK_HEIGHT)
        # cenas uma atrás da outra (sem "subir", que precisa da janela principal)
        self.orak.idle = IdleDirector(gap=(0.6, 1.6), first=0.6, exclude=frozenset({"subir"}))
        self.orak.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.orak.move(0, 0)
        self.resize(self.orak.width(), self.orak.height())
        self._tip = QTimer(self)
        self._tip.timeout.connect(self._update_tip)
        self._tip.start(500)
        self._update_tip()

    def show_centered(self) -> None:
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        self.show()

    def _update_tip(self) -> None:
        frac = self.progress()
        pct = f" · {int(min(frac, 0.99) * 100)}%" if isinstance(frac, (int, float)) and frac > 0 else ""
        self.orak.setToolTip("Preparando tudo para você" + pct)

    def stop(self) -> None:
        self._tip.stop()
        self.close()

    def keyPressEvent(self, e):  # noqa: N802 - Esc não fecha: o ORAKION ainda está preparando
        e.ignore()
