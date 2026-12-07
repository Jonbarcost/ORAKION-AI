"""Refina a base animável do ORAK (determinístico, reprodutível).

Entrada: assets/orak/orak_base_animavel.png do pacote aprovado (preservado intacto em docs/design/orak/pacote/).
Saída:   src/orakion/command/assets/orak/orak_base_refinada.png

O pacote reconstruiu a região dos olhos, mas deixou uma costura elíptica (borda mais clara em y≈118 e y≈178)
que fica visível quando os olhos se movem. Aqui a região elíptica é preenchida por interpolação harmônica
(equação de Laplace) a partir dos pixels vizinhos, com ruído fino monocromático semelhante ao da face.
Fora da elipse nenhum pixel muda: anel, manto, emblema e silhueta são idênticos ao original.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/design/orak/pacote/assets/orak/orak_base_animavel.png"
OUT = ROOT / "src/orakion/command/assets/orak/orak_base_refinada.png"
CX, CY, RX, RY = 144.5, 148.0, 86.0, 40.0  # elipse que cobre a costura (coordenadas da arte 279×409)


def main(src=SRC, out=OUT):
    im = np.asarray(Image.open(src).convert("RGBA")).astype(np.float64)
    h, w = im.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    inside = ((xx - CX) / RX) ** 2 + ((yy - CY) / RY) ** 2 <= 1.0
    rgb = im[..., :3].copy()
    for _ in range(4000):  # Jacobi: converge para a solução harmônica com contorno fixo
        avg = (np.roll(rgb, 1, 0) + np.roll(rgb, -1, 0) + np.roll(rgb, 1, 1) + np.roll(rgb, -1, 1)) / 4
        rgb[inside] = avg[inside]
    ring = inside ^ (((xx - CX) / (RX + 6)) ** 2 + ((yy - CY) / (RY + 6)) ** 2 <= 1.0)
    orig = im[..., :3]
    local = (np.roll(orig, 1, 0) + np.roll(orig, -1, 0) + np.roll(orig, 1, 1) + np.roll(orig, -1, 1)) / 4
    noise_std = (orig - local)[ring].std(axis=0)  # só a textura fina (alta frequência), não o degradê
    rng = np.random.default_rng(20261207)
    # ruído monocromático (mesmo valor nos 3 canais), metade da amplitude: evita granulado colorido
    rgb[inside] += rng.normal(0, 1, (int(inside.sum()), 1)) * float(noise_std.mean()) * 0.5
    res = im.copy()
    res[..., :3][inside] = np.clip(rgb[inside], 0, 255)
    Image.fromarray(res.round().astype(np.uint8), "RGBA").save(out, optimize=True)
    changed = int((np.abs(res - im).sum(axis=2) > 0).sum())
    print(f"{out.name}: {changed} pixels alterados (somente dentro da elipse facial)")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:3]))
