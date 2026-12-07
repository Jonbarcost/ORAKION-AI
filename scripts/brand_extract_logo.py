"""Gera os arquivos vetoriais do logo oficial ORAKION a partir do PNG fornecido pelo proprietário.

Nada é redesenhado:
- Símbolo: anel concêntrico com abertura de cortes radiais e ponto vermelho. Os parâmetros são MEDIDOS no
  original: ajuste de círculo por mínimos quadrados nas bordas; ângulos dos cortes por PCA dos pixels de
  borda; ponto por centróide/área com alfa estimado.
- Wordmark: as letras originais são vetorizadas com potrace (alfa do original ampliado 4×, limiar 50%).
  Não há substituição por outra fonte.
- A marca d'água do gerador de imagem (canto inferior direito) fica fora do recorte.
- Fidelidade: o SVG é rasterizado de volta na escala original e comparado ao original por IoU (relatório
  JSON).

Uso: python scripts/brand_extract_logo.py ORIGINAL.png SAIDA_DIR
Requer: numpy, Pillow, potrace (CLI), PySide6 (QtSvg) para a verificação.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image


def circle_fit(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    a = np.c_[2 * x, 2 * y, np.ones_like(x)]
    c, *_ = np.linalg.lstsq(a, x ** 2 + y ** 2, rcond=None)
    return c[0], c[1], math.sqrt(c[2] + c[0] ** 2 + c[1] ** 2)


def robust_fit(x, y, tol=4.0, start=None):
    cx, cy, r = start or circle_fit(x, y)
    for _ in range(4):
        k = np.abs(np.hypot(x - cx, y - cy) - r) < tol
        cx, cy, r = circle_fit(x[k], y[k])
    resid = np.hypot(x[k] - cx, y[k] - cy) - r
    return (cx, cy, r), float(resid.std()), int(k.sum())


def edges(m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    er = m.copy()
    er[1:-1, 1:-1] = m[1:-1, 1:-1] & m[:-2, 1:-1] & m[2:, 1:-1] & m[1:-1, :-2] & m[1:-1, 2:]
    ey, ex = np.nonzero(m & ~er)
    return ex.astype(float), ey.astype(float)


def main(src: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    im = np.asarray(Image.open(src).convert("RGB")).astype(float)
    h, w, _ = im.shape
    lum = im.mean(2)
    light = lum > 140
    # separa símbolo (bloco superior) e wordmark (linha de texto) pelas faixas horizontais vazias
    rows = light.any(1)
    bands, start = [], None
    for y in range(h):
        if rows[y] and start is None:
            start = y
        if not rows[y] and start is not None:
            bands.append((start, y - 1))
            start = None
    bands = [b for b in bands if b[1] - b[0] > 40]
    (sy0, sy1), (ty0, ty1) = bands[0], bands[1]
    sym = light.copy()
    sym[: sy0] = False
    sym[sy1 + 1:] = False
    ex, ey = edges(sym)
    cx0, cy0 = ex.mean(), ey.mean()
    rr = np.hypot(ex - cx0, ey - cy0)
    (cx, cy, r_out), s_out, n_out = robust_fit(ex[rr > np.percentile(rr, 60)], ey[rr > np.percentile(rr, 60)])
    r2 = np.hypot(ex - cx, ey - cy)
    # abertura: ângulos sem pixels claros
    ys, xs = np.nonzero(sym)
    ang = np.degrees(np.arctan2(ys - cy, xs - cx))
    hist, _ = np.histogram(ang, bins=1440, range=(-180, 180))
    empty = np.nonzero(hist == 0)[0] / 4 - 180
    g0, g1 = float(empty.min()), float(empty.max()) + 0.25
    a2 = np.degrees(np.arctan2(ey - cy, ex - cx))
    inner = (r2 > r_out * 0.4) & (r2 < r_out * 0.9) & ((a2 < g0 - 6) | (a2 > g1 + 6))  # sem as bordas dos cortes
    (icx, icy, r_in), s_in, n_in = robust_fit(ex[inner], ey[inner], start=(cx, cy, float(np.median(r2[inner]))))
    cuts = []
    for target in (g0, g1):
        s = (np.abs(a2 - target) < 3) & (r2 > r_in + 3) & (r2 < r_out - 3)
        p = np.c_[ex[s], ey[s]]
        mu = p.mean(0)
        cuts.append(float(np.degrees(np.arctan2(mu[1] - cy, mu[0] - cx))))
    # ponto vermelho: alfa por projeção fundo→vermelho
    red_mask = (im[..., 0] > 200) & (im[..., 1] < 130) & (im[..., 2] < 110)
    ry, rx = np.nonzero(red_mask)
    red = np.median(im[red_mask], 0)
    y0, y1, x0, x1 = ry.min() - 20, ry.max() + 20, rx.min() - 20, rx.max() + 20
    bg = np.median(np.r_[im[y0, x0:x1], im[y1, x0:x1]], 0)
    d = red - bg
    al = np.clip(((im[y0:y1, x0:x1] - bg) @ d) / (d @ d), 0, 1)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    area = al.sum()
    dot = (float((xx * al).sum() / area), float((yy * al).sum() / area), math.sqrt(area / math.pi))
    ivory = np.median(im[sym & (lum > 200)], 0)

    # ---------------------------------------------------------------- SVG do símbolo (unidade: R_out = 100)
    k = 100.0 / r_out

    def pt(a_deg, r):
        a = math.radians(a_deg)
        return 100 + r * k * math.cos(a), 100 + r * k * math.sin(a)

    a_start, a_end = cuts[1], cuts[0] + 360  # do corte direito, em sentido horário (y para baixo), até o de cima
    o1, o2 = pt(a_start, r_out), pt(a_end, r_out)
    i2, i1 = pt(a_end, r_in), pt(a_start, r_in)
    large = 1 if (a_end - a_start) > 180 else 0
    hexc = "#{:02X}{:02X}{:02X}"
    iv_hex = hexc.format(*[round(v) for v in ivory])
    red_hex = hexc.format(*[round(v) for v in red])
    ring_d = (f"M{o1[0]:.3f} {o1[1]:.3f} A{100:.3f} {100:.3f} 0 {large} 1 {o2[0]:.3f} {o2[1]:.3f} "
              f"L{i2[0]:.3f} {i2[1]:.3f} A{r_in * k:.3f} {r_in * k:.3f} 0 {large} 0 {i1[0]:.3f} {i1[1]:.3f} Z")
    dcx, dcy = 100 + (dot[0] - cx) * k, 100 + (dot[1] - cy) * k
    sym_body = (f'<path fill="{iv_hex}" d="{ring_d}"/>'
                f'<circle fill="{red_hex}" cx="{dcx:.3f}" cy="{dcy:.3f}" r="{dot[2] * k:.3f}"/>')
    (out / "orakion_simbolo.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">{sym_body}</svg>\n', encoding="utf-8")

    # ---------------------------------------------------------------- wordmark via potrace
    pad = 12
    tx = np.nonzero(light[ty0:ty1 + 1].any(0))[0]
    wx0, wx1 = int(tx.min()) - pad, int(tx.max()) + pad
    wy0, wy1 = ty0 - pad, ty1 + pad
    crop = im[wy0:wy1, wx0:wx1]
    bg_w = np.median(np.r_[crop[0], crop[-1], crop[:, 0], crop[:, -1]], 0)
    dv = ivory - bg_w
    alpha = np.clip(((crop - bg_w) @ dv) / (dv @ dv), 0, 1)
    up = 4
    big = Image.fromarray((alpha * 255).astype(np.uint8)).resize((alpha.shape[1] * up, alpha.shape[0] * up),
                                                                 Image.Resampling.LANCZOS)
    with tempfile.TemporaryDirectory() as td:
        pbm = Path(td) / "w.pbm"
        Image.fromarray(np.asarray(big) < 128).save(pbm)  # potrace traça o preto: letras = preto
        svg_t = Path(td) / "w.svg"
        subprocess.run(["potrace", str(pbm), "-s", "-o", str(svg_t), "--turdsize", "8", "--alphamax", "1.0",
                        "--opttolerance", "0.2", "--unit", "1", "--flat"], check=True)
        traced = svg_t.read_text()
    paths = re.findall(r'<path d="([^"]+)"', traced, flags=re.S)
    tr = re.search(r'transform="([^"]+)"', traced).group(1)
    # transform do potrace: translate(0,H) scale(0.1,-0.1) em unidades de pixel ampliado → voltar ao original
    sx = 1.0 / up
    word_w, word_h = (wx1 - wx0), (wy1 - wy0)
    word_body = (f'<g fill="{iv_hex}" transform="scale({sx:.6f}) {tr}">'
                 + "".join(f'<path d="{" ".join(p.split())}"/>' for p in paths) + "</g>")
    (out / "orakion_wordmark.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {word_w} {word_h}">{word_body}</svg>\n',
        encoding="utf-8")

    # ---------------------------------------------------------------- lockup oficial (vertical, como no original)
    sym_box = (cx - r_out, cy - r_out, 2 * r_out)  # em pixels do original
    lx0 = min(sym_box[0], wx0) - 40
    lx1 = max(sym_box[0] + sym_box[2], wx1) + 40
    ly0, ly1 = sym_box[1] - 40, wy1 + 40
    lock = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {lx1 - lx0:.1f} {ly1 - ly0:.1f}">'
            f'<g transform="translate({sym_box[0] - lx0:.3f} {sym_box[1] - ly0:.3f}) scale({r_out / 100:.6f})">'
            f"{sym_body}</g>"
            f'<g transform="translate({wx0 - lx0:.3f} {wy0 - ly0:.3f})">{word_body}</g></svg>\n')
    (out / "orakion_logo.svg").write_text(lock, encoding="utf-8")

    # ---------------------------------------------------------------- verificação de fidelidade (IoU)
    report = {
        "fonte": src.name, "tamanho_original": [w, h],
        "anel": {"centro": [round(cx, 2), round(cy, 2)], "raio_externo": round(r_out, 2),
                 "raio_interno": round(r_in, 2), "centro_interno": [round(icx, 2), round(icy, 2)],
                 "desvio_borda_px": [round(s_out, 3), round(s_in, 3)], "pontos": [n_out, n_in],
                 "cortes_graus": [round(c, 2) for c in cuts], "abertura_graus": round(cuts[1] - cuts[0], 2)},
        "ponto": {"centro": [round(dot[0], 2), round(dot[1], 2)], "raio": round(dot[2], 2)},
        "cores": {"marfim": iv_hex, "vermelho": red_hex, "fundo": hexc.format(*[round(v) for v in bg])},
        "wordmark_px": [int(wx0), int(wy0), int(word_w), int(word_h)],
        "potrace_paths": len(paths),
    }
    try:
        report["fidelidade"] = verify(out, im, sym, (cx, cy, r_out), (wx0, wy0, word_w, word_h), alpha, red_mask)
    except ImportError:
        report["fidelidade"] = "não verificada (PySide6 ausente)"
    (out / "extracao.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def verify(out, im, sym_mask, ring, word_box, word_alpha, red_mask):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841

    def raster(svg: Path, wpx: int, hpx: int) -> np.ndarray:
        img = QImage(wpx, hpx, QImage.Format.Format_RGBA8888)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(str(svg)).render(p, QRectF(0, 0, wpx, hpx))
        p.end()
        return np.frombuffer(img.constBits(), np.uint8).reshape(hpx, wpx, 4).astype(float)

    cx, cy, r = ring
    side = int(round(2 * r))
    x0, y0 = int(round(cx - r)), int(round(cy - r))
    s = raster(out / "orakion_simbolo.svg", side, side)
    ring_pred = (s[..., 3] > 127) & (s[..., 0] > 200) & (s[..., 1] > 200)
    red_pred = (s[..., 3] > 127) & (s[..., 1] < 150)
    ring_true = sym_mask[y0:y0 + side, x0:x0 + side] & ~red_mask[y0:y0 + side, x0:x0 + side]
    ring_true &= im[y0:y0 + side, x0:x0 + side].mean(2) > 180
    red_true = red_mask[y0:y0 + side, x0:x0 + side]

    def iou(a, b):
        return round(float((a & b).sum() / max(1, (a | b).sum())), 4)

    wx0, wy0, ww, wh = word_box
    wr = raster(out / "orakion_wordmark.svg", ww, wh)
    return {"anel_iou": iou(ring_pred, ring_true), "ponto_iou": iou(red_pred, red_true),
            "wordmark_iou": iou(wr[..., 3] > 127, word_alpha > 0.5)}


if __name__ == "__main__":
    rep = main(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(rep, indent=2, ensure_ascii=False))
