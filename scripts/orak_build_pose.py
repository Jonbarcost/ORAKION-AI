"""Camadas da pose GUIDING (gesto de apontar) derivadas da arte aprovada, sem desenho novo de textura.

O conceito aprovado (ORAK_conceito_aprovado.png, "02 GUIDING / HELPFUL") mostra o gesto como a aba lateral do
manto erguida como manga, indicando o caminho. Aqui a própria aba da arte original é recortada (borda externa
pelo alfa, borda interna pela linha laranja de recorte) e girada em tempo de execução em torno do ombro, sob a
gola. O que a aba deixa à mostra é preenchido por interpolação harmônica dos pixels vizinhos (o mesmo método
usado na face), com nova silhueta lateral do manto pendente e brilho de borda amostrado da arte.

Saídas em src/orakion/command/assets/orak/:
  orak_pose_corpo_{esq,dir}.png — base sem a aba daquele lado (aba vazia preenchida)
  orak_pose_aba_{esq,dir}.png   — só a aba, nas coordenadas da arte (em tempo de execução recebe uma
                                  transformação afim de triângulo: ombro fixo, ponta erguida até o alvo,
                                  bainha pendendo da ponta de volta ao corpo)
  orak_pose_gola.png             — gola (desenhada sobre a raiz da aba)
  orak_pose_cabeca.png           — cabeça/anel (desenhada por último: a manga passa por trás do anel)
  orak_pose.json                 — pivôs e ângulos de repouso medidos

Uso: python scripts/orak_build_pose.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "orakion" / "command" / "assets" / "orak"
SS = 4  # superamostragem das máscaras

# Linha laranja interna da aba esquerda (traçada na arte, coordenadas 279×409), do ombro à ponta.
LEFT_RIM = [(115, 268), (114, 280), (112, 292), (110, 300), (104, 308), (96, 316), (86, 325), (74, 334),
            (60, 342), (46, 348), (30, 351), (21, 352)]
# Nova silhueta do manto pendente sob o braço erguido (do ombro até encontrar a dobra inferior existente).
LEFT_SIDE = [(80, 266), (76, 282), (70, 300), (62, 320), (52, 338), (42, 352), (34, 358)]
PIVOT_LEFT = (100.0, 271.0)
COLLAR = dict(cx=140.0, cy=258.5, rx=75.0, ry=13.0)
HEAD = dict(cx=144.0, cy=148.0, r=139.0, y_max=251.0)


def poly_mask(shape, pts) -> np.ndarray:
    h, w = shape
    img = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(img).polygon([(x * SS, y * SS) for x, y in pts], fill=255)
    return np.asarray(img.resize((w, h), Image.Resampling.BOX)).astype(float) / 255.0


def ellipse_mask(shape, cx, cy, rx, ry) -> np.ndarray:
    h, w = shape
    img = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(img).ellipse([(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS], fill=255)
    return np.asarray(img.resize((w, h), Image.Resampling.BOX)).astype(float) / 255.0


def harmonic_fill(rgb: np.ndarray, known: np.ndarray, unknown: np.ndarray, iters=4000) -> np.ndarray:
    """Resolve Laplace em `unknown` com contorno nos pixels `known` (Jacobi)."""
    out = rgb.copy()
    m = unknown.astype(bool)
    # inicialização pela média dos conhecidos próximos
    out[m] = rgb[known.astype(bool)].mean(0)
    for _ in range(iters):
        avg = 0.25 * (np.roll(out, 1, 0) + np.roll(out, -1, 0) + np.roll(out, 1, 1) + np.roll(out, -1, 1))
        out[m] = avg[m]
    return out


def mirror_pts(pts, axis):
    return [(2 * axis - x, y) for x, y in pts]


def build_side(base: np.ndarray, rim, side_line, pivot, axis_x: float | None):
    h, w, _ = base.shape
    alpha = base[..., 3] / 255.0
    if axis_x is not None:  # lado direito: espelha os traçados e ajusta a linha laranja pela arte real
        rim = mirror_pts(rim, axis_x)
        side_line = mirror_pts(side_line, axis_x)
        pivot = (2 * axis_x - pivot[0], pivot[1])
        r, g, b = base[..., 0], base[..., 1], base[..., 2]
        score = (r - 0.5 * g - 0.5 * b) * alpha
        snapped = []
        for x, y in rim:
            xi, yi = int(round(x)), int(round(y))
            win = score[yi, max(0, xi - 4):xi + 5]
            snapped.append((max(0, xi - 4) + int(np.argmax(win)) if win.max() > 40 else x, y))
        rim = snapped
    sign = -1 if axis_x is None else 1  # -1: aba à esquerda
    # polígono da aba: borda externa bem fora (o alfa real recorta), linha laranja +1,5 px para dentro do forro
    outer_far = [(x + sign * 14, y) for x, y in side_line[:1]] + [(rim[-1][0] + sign * 10, rim[-1][1] + 6)]
    rim_in = [(x - sign * 1.5, y + 1.5) for x, y in rim]
    top_y = 266  # abaixo da ponta da gola: a aba não leva pixels da gola
    flap_poly = [(rim[0][0] - sign * 1.5, top_y)] + rim_in + outer_far[::-1] + [(side_line[0][0] + sign * 14, top_y)]
    flap = poly_mask((h, w), flap_poly) * alpha
    # região que fica exposta: dentro da aba e do lado de dentro da nova silhueta
    inside_poly = side_line + [(x - sign * 3, y + 3) for x, y in rim[::-1]]  # avança sob a linha laranja
    inside = poly_mask((h, w), inside_poly)
    vacated = np.clip(flap / np.maximum(alpha, 1e-6), 0, 1)
    fill_alpha = np.clip(inside, 0, 1) * (vacated > 0.02)
    # contorno conhecido: pixels opacos fora da aba (corpo, forro inferior)
    known = (alpha > 0.9) & (vacated < 0.05)
    unknown = (fill_alpha > 0) | ((vacated > 0.05) & (inside > 0))
    rgb = base[..., :3].astype(float)
    # escurece o lado da nova silhueta (sombra do braço erguido): pixels-fantasma escuros fora dela
    shadow = rgb.copy()
    edge_ring = (inside < 0.5) & (vacated > 0.3)
    dark = np.median(rgb[(alpha > 0.95) & (rgb.mean(2) < 45)], 0)
    shadow[edge_ring] = dark * 0.75
    known2 = known | edge_ring
    filled = harmonic_fill(shadow, known2, unknown & ~known2)
    rng = np.random.default_rng(20261207)
    noise = rng.normal(0, 1, (h, w))
    noise = noise - 0.25 * (np.roll(noise, 1, 0) + np.roll(noise, -1, 0) + np.roll(noise, 1, 1) + np.roll(noise, -1, 1))
    tex = (rgb[(alpha > 0.95) & (rgb.mean(2) < 60)].std(0).mean()) * 0.10
    sm = 0.2 * (noise + np.roll(noise, 1, 0) + np.roll(noise, -1, 0) + np.roll(noise, 1, 1) + np.roll(noise, -1, 1))
    filled = filled + sm[..., None] * tex
    # dobras suaves do tecido pendente: faixas largas paralelas à silhueta, amplitude baixa
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    sx0, sy0 = side_line[0]
    sx1, sy1 = side_line[-1]
    dlen = math.hypot(sx1 - sx0, sy1 - sy0)
    perp = ((xx - sx0) * (sy1 - sy0) - (yy - sy0) * (sx1 - sx0)) / dlen
    filled = filled * (1 + 0.10 * np.sin(perp / 7.0))[..., None]
    # brilho de borda ao longo da nova silhueta, cor amostrada da borda iluminada original
    rim_px = (base[..., 0] > 170) & (base[..., 1] > 50) & (base[..., 1] < 150) & (base[..., 3] > 200)
    rim_col = np.median(rgb[rim_px], 0)
    sil = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(sil).line([(x * SS, y * SS) for x, y in side_line], fill=255, width=int(1.3 * SS))
    sil_m = np.asarray(sil.resize((w, h), Image.Resampling.BOX)).astype(float) / 255.0 * 0.55
    sil_m *= np.clip((np.arange(h)[:, None] - 268) / 40.0, 0, 1)  # mais luz embaixo, sombra junto ao ombro
    filled = filled * (1 - sil_m[..., None]) + rim_col * sil_m[..., None]
    # corpo sem a aba: fora da aba, original; dentro, preenchimento recortado pela nova silhueta
    body = base.astype(float).copy()
    keep = 1 - vacated
    new_a = alpha * keep + fill_alpha * vacated
    mix = np.where(new_a[..., None] > 0, (rgb * (alpha * keep)[..., None] + filled * (fill_alpha * vacated)[..., None])
                   / np.maximum(new_a[..., None], 1e-6), 0)
    body[..., :3] = mix
    body[..., 3] = new_a * 255
    flap_img = base.astype(float).copy()
    flap_img[..., 3] = flap * 255
    # ângulo de repouso: do pivô à ponta da aba
    tip = rim[-1]
    rest = math.degrees(math.atan2(tip[1] - pivot[1], tip[0] - pivot[0]))
    return body, flap_img, pivot, rest, tip, (side_line[0], rim[0], rim[-1])


def main() -> None:
    base = np.asarray(Image.open(ASSETS / "orak_base_refinada.png").convert("RGBA")).astype(float)
    h, w, _ = base.shape
    alpha = base[..., 3]
    rows = [(np.nonzero(alpha[y] > 128)[0]) for y in range(262, 352)]
    axis = float(np.median([(r.min() + r.max()) / 2 for r in rows if len(r)]))
    meta = {"arte": [w, h], "eixo_simetria_x": round(axis, 2)}
    # Gola e cabeça são redesenhadas sobre a raiz da manga, mas só no INTERIOR OPACO da arte: cor idêntica sobre
    # cor idêntica não muda nada na pose de repouso, e o contorno suavizado da silhueta nunca é composto duas vezes.
    yy, _xx = np.mgrid[0:h, 0:w]
    head_bin = (ellipse_mask((h, w), HEAD["cx"], HEAD["cy"], HEAD["r"], HEAD["r"]) > 0.5) & (yy < HEAD["y_max"])
    gola_bin = (ellipse_mask((h, w), **COLLAR) > 0.5) & ~head_bin
    for side, ax in (("esq", None), ("dir", axis)):
        body, flap, pivot, rest, tip, tri = build_side(base, LEFT_RIM, LEFT_SIDE, PIVOT_LEFT, ax)
        Image.fromarray(np.clip(body, 0, 255).astype(np.uint8), "RGBA").save(ASSETS / f"orak_pose_corpo_{side}.png")
        Image.fromarray(np.clip(flap, 0, 255).astype(np.uint8), "RGBA").save(ASSETS / f"orak_pose_aba_{side}.png")
        meta[side] = {"pivo": [round(pivot[0], 2), round(pivot[1], 2)], "angulo_repouso": round(rest, 2),
                      # triângulo da aba: raiz externa (ombro), raiz interna (junto ao corpo), ponta
                      "triangulo": [[round(v, 2) for v in pt] for pt in tri]}
    for name, mask in (("gola", gola_bin), ("cabeca", head_bin)):
        layer = base.copy()
        opaque = alpha >= 250
        for _ in range(3):  # recua 3 px da silhueta: a emenda fica dentro de áreas de cor contínua
            opaque = (opaque & np.roll(opaque, 1, 0) & np.roll(opaque, -1, 0)
                      & np.roll(opaque, 1, 1) & np.roll(opaque, -1, 1))
        if name == "cabeca":
            mask = mask & (yy > 190)  # só a parte de baixo do anel, por onde a manga pode passar
        layer[..., 3] = 255.0 * mask * opaque
        Image.fromarray(np.clip(layer, 0, 255).astype(np.uint8), "RGBA").save(ASSETS / f"orak_pose_{name}.png")
    (ASSETS / "orak_pose.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
