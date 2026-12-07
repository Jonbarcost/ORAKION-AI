"""Logo oficial ORAKION (fornecido pelo proprietário em 2026-12-07; vetorizado por scripts/brand_extract_logo.py).

O logo é a marca institucional e não deve ser confundido com o ORAK nem derivado dele.
"""

from __future__ import annotations

from functools import cache
from importlib import resources

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QSizePolicy, QWidget

from orakion.command import theme

SYMBOL, WORDMARK, LOGO = "orakion_simbolo.svg", "orakion_wordmark.svg", "orakion_logo.svg"


@cache
def renderer(name: str) -> QSvgRenderer:
    data = resources.files("orakion.command").joinpath("assets", "brand", name).read_bytes()
    r = QSvgRenderer(data)
    if not r.isValid():
        raise RuntimeError(f"SVG do logo inválido: {name}")
    return r


def pixmap(name: str, width: int, *, dpr: float = 1.0, opacity: float = 1.0) -> QPixmap:
    """Renderiza mantendo a proporção do viewBox; nítido em qualquer DPI."""
    r = renderer(name)
    vb = r.viewBoxF()
    h = round(width * vb.height() / vb.width())
    pm = QPixmap(round(width * dpr), round(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setOpacity(opacity)
    r.render(p, QRectF(0, 0, width, h))
    p.end()
    return pm


def app_icon() -> QIcon:
    """Símbolo oficial sobre placa azul-marinho arredondada (legível em barras de tarefa claras e escuras)."""
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
        p.fillPath(path, QColor(theme.NAVY))
        m = s * 0.14
        renderer(SYMBOL).render(p, QRectF(m, m, s - 2 * m, s - 2 * m))
        p.end()
        icon.addPixmap(pm)
    return icon


class LogoWidget(QWidget):
    """Desenha um SVG do logo centralizado, com proporção preservada."""

    def __init__(self, name: str = LOGO, *, max_width: int = 132, parent: QWidget | None = None):
        super().__init__(parent)
        self._name = name
        self._max_w = max_width
        vb = renderer(name).viewBoxF()
        self._ratio = vb.height() / vb.width()
        self.setAccessibleName("Logo ORAKION")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(max_width * self._ratio) + 8)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._max_w, round(self._max_w * self._ratio) + 8)

    def paintEvent(self, e):  # noqa: N802
        w = min(self._max_w, self.width())
        h = w * self._ratio
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer(self._name).render(p, QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h))
