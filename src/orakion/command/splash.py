"""Tela "Preparando tudo para você" (pedido do proprietário, 2026-12-11).

Ao abrir o ORAKION aparece só o ORAK, grande, vivo e em movimento (gira, olha para cima, cochila, brinca, muda de
fisionomia), com frases no estilo da preparação do Windows. Enquanto isso o modelo de conversa é carregado na
memória; a janela principal só abre quando o ORAKION está pronto para responder (ou quando a carga falha: aí abre
e mostra o motivo). A arte do ORAK não é redesenhada: é o mesmo widget da interface, com cenas seguidas.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from orakion.command import theme
from orakion.command.orak.idle import IdleDirector
from orakion.command.orak.widget import OrakWidget

PHRASES = [
    "Preparando tudo para você",
    "Isso pode levar alguns minutos",
    "Carregando a inteligência local",
    "Organizando a memória e os documentos",
    "Quase pronto",
]
PHRASE_S = 5.0


class SplashScreen(QWidget):
    """Janela sem moldura, em tela cheia: o ORAK em cena contínua e as frases que se alternam."""

    def __init__(self, progress=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("ORAKION AI")
        self.progress = progress or (lambda: None)  # função que devolve a fração carregada (0..1) ou None
        self.orak = OrakWidget(height=112, parent=self)
        # cenas uma atrás da outra (sem "subir", que precisa da janela principal)
        self.orak.idle = IdleDirector(gap=(0.6, 1.6), first=0.8, exclude=frozenset({"subir"}))
        self.orak.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(50)
        self.frames = 0

    def t(self) -> float:
        return self._clock.elapsed() / 1000.0

    def phrase(self) -> str:
        return PHRASES[int(self.t() // PHRASE_S) % len(PHRASES)]

    def stop(self) -> None:
        self._timer.stop()
        self.close()

    def keyPressEvent(self, e):  # noqa: N802 - Esc não fecha: o ORAKION ainda está preparando
        e.ignore()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        h = max(160, int(self.height() * 0.38))
        self.orak.set_height(h, max_h=600)
        self.orak.move((self.width() - self.orak.width()) // 2, int(self.height() * 0.50) - h)

    # ------------------------------------------------------------------ desenho
    def paintEvent(self, e):  # noqa: N802
        self.frames += 1
        t = self.t()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)  # azul-marinho que respira devagar, como a preparação do Windows
        k = 0.5 + 0.5 * math.sin(t * 0.35)
        g.setColorAt(0, QColor(theme.NAVY))
        g.setColorAt(1, QColor(18 + int(10 * k), 28 + int(12 * k), 52 + int(18 * k)))
        p.fillRect(self.rect(), g)
        f = QFont()
        f.setPixelSize(max(18, int(h * 0.034)))
        f.setWeight(QFont.Weight.Light)
        p.setFont(f)
        c = QColor(theme.IVORY)
        c.setAlpha(int(255 * self._fade(t)))
        p.setPen(c)
        p.drawText(QRectF(0, h * 0.60, w, h * 0.08), Qt.AlignmentFlag.AlignCenter, self.phrase())
        f2 = QFont()
        f2.setPixelSize(max(12, int(h * 0.017)))
        p.setFont(f2)
        c2 = QColor(theme.IVORY)
        c2.setAlpha(150)
        p.setPen(c2)
        frac = self.progress()
        sub = "Não desligue o computador"
        if isinstance(frac, (int, float)) and frac > 0:
            sub = f"{int(min(frac, 0.99) * 100)}%  ·  " + sub
        p.drawText(QRectF(0, h * 0.68, w, h * 0.05), Qt.AlignmentFlag.AlignCenter, sub)
        self._paint_dots(p, w / 2, h * 0.77, t)
        p.end()

    def _fade(self, t: float) -> float:
        x = t % PHRASE_S
        return min(1.0, x / 0.6, (PHRASE_S - x) / 0.6)

    def _paint_dots(self, p: QPainter, cx: float, cy: float, t: float) -> None:
        """Cinco pontos girando em círculo, como o indicador do Windows."""
        r = 16
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(5):
            a = (t * 2.6 - i * 0.32) % (2 * math.pi)
            c = QColor(theme.IVORY)
            c.setAlpha(255 - i * 40)
            p.setBrush(c)
            p.drawEllipse(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)), 3, 3)
