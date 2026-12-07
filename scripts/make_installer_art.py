"""Gera a arte do instalador Windows a partir dos assets OFICIAIS (logo vetorizado e arte aprovada do ORAK).

Saída (packaging/windows/art/):
  orakion.ico            ícone multi-resolução (16–256), símbolo sobre placa azul-marinho
  welcome.bmp            164×314 (MUI2 boas-vindas/conclusão): logo, ORAK discreto, fundo azul-marinho
  header.bmp             150×57  (MUI2 cabeçalho): wordmark sobre azul-marinho
Nenhuma forma da marca é redesenhada: tudo é renderizado dos SVG/PNG versionados.

Uso: QT_QPA_PLATFORM=offscreen python scripts/make_installer_art.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QRadialGradient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from orakion.command import brand, theme  # noqa: E402

OUT = ROOT / "packaging" / "windows" / "art"
ORAK_PNG = ROOT / "src" / "orakion" / "command" / "assets" / "orak" / "orak_base_refinada.png"


def background(img: QImage) -> QPainter:
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    g = QLinearGradient(0, 0, 0, img.height())
    g.setColorAt(0, QColor(theme.NAVY))
    g.setColorAt(1, QColor("#070C17"))
    p.fillRect(img.rect(), g)
    return p


def render_svg(p: QPainter, name: str, rect: QRectF) -> None:
    r = brand.renderer(name)
    s = r.defaultSize()
    k = min(rect.width() / s.width(), rect.height() / s.height())
    w, h = s.width() * k, s.height() * k
    r.render(p, QRectF(rect.x() + (rect.width() - w) / 2, rect.y() + (rect.height() - h) / 2, w, h))


def welcome() -> QImage:
    img = QImage(164, 314, QImage.Format_RGB32)
    p = background(img)
    glow = QRadialGradient(QPointF(82, 92), 70)
    glow.setColorAt(0, QColor(255, 78, 55, 28))
    glow.setColorAt(1, QColor(255, 78, 55, 0))
    p.fillRect(img.rect(), glow)
    render_svg(p, brand.LOGO, QRectF(22, 26, 120, 150))
    orak = QImage(str(ORAK_PNG))
    if not orak.isNull():
        h = 96
        w = orak.width() * h / orak.height()
        p.setOpacity(0.92)
        p.drawImage(QRectF(164 - w - 10, 314 - h - 12, w, h), orak)
        p.setOpacity(1.0)
    pen = QColor(theme.ACCENT)
    p.fillRect(QRectF(22, 196, 28, 2), pen)
    p.end()
    return img


def header() -> QImage:
    img = QImage(150, 57, QImage.Format_RGB32)
    p = background(img)
    render_svg(p, brand.SYMBOL, QRectF(8, 10, 37, 37))
    render_svg(p, brand.WORDMARK, QRectF(50, 18, 92, 21))
    p.end()
    return img


def icon_sizes() -> list[QImage]:
    out = []
    for s in (256, 64, 48, 32, 24, 16):
        img = QImage(s, s, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(theme.NAVY))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
        m = s * 0.14
        render_svg(p, brand.SYMBOL, QRectF(m, m, s - 2 * m, s - 2 * m))
        p.end()
        out.append(img)
    return out


def write_ico(images: list[QImage], path: Path) -> None:
    """ICO com imagens PNG embutidas (formato aceito pelo Windows Vista+ e pelo NSIS)."""
    import struct

    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    blobs = []
    for img in images:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        blobs.append(bytes(ba))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for img, blob in zip(images, blobs, strict=True):
        w = img.width() if img.width() < 256 else 0
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(header + entries + b"".join(blobs))


def main() -> int:
    QGuiApplication.instance() or QGuiApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    welcome().save(str(OUT / "welcome.bmp"), "BMP")
    header().save(str(OUT / "header.bmp"), "BMP")
    write_ico(icon_sizes(), OUT / "orakion.ico")
    print("Arte gerada em", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
