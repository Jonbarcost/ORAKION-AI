"""Matemática do olhar (sem Qt; testável).

- Vetor rosto→cursor normalizado, com zona morta perto do rosto e saturação gradual com a distância.
- Limite ELÍPTICO em coordenadas da arte (os olhos nunca saem da face escura).
- Amortecimento exponencial por delta de tempo: independe da taxa de quadros, sem saltos.
Nenhuma coordenada é armazenada além do alvo atual.
"""

from __future__ import annotations

import math

MAX_DX = 14.0  # pixels da arte (279×409); no extremo o halo dos olhos ocupa no máximo 0,955 da elipse facial
MAX_DY = 8.0
DEAD_ZONE = 14.0  # pixels de tela
FULL_AT = 220.0  # distância (tela) a partir da qual o deslocamento é máximo
TAU_S = 0.14  # constante de tempo do amortecimento (100–180 ms)


def target_offset(face_x: float, face_y: float, cur_x: float, cur_y: float, *, max_dx: float = MAX_DX,
                  max_dy: float = MAX_DY, dead_zone: float = DEAD_ZONE, full_at: float = FULL_AT
                  ) -> tuple[float, float]:
    dx, dy = cur_x - face_x, cur_y - face_y
    d = math.hypot(dx, dy)
    if d <= dead_zone:
        return 0.0, 0.0
    k = min(1.0, (d - dead_zone) / max(1.0, full_at - dead_zone))
    k = k * (2 - k)  # saída suave (ease-out)
    ux, uy = dx / d, dy / d
    return clamp_ellipse(ux * max_dx * k, uy * max_dy * k, max_dx, max_dy)


def clamp_ellipse(x: float, y: float, rx: float = MAX_DX, ry: float = MAX_DY) -> tuple[float, float]:
    r = (x / rx) ** 2 + (y / ry) ** 2
    if r <= 1.0:
        return x, y
    s = 1.0 / math.sqrt(r)
    return x * s, y * s


def smooth(cur: tuple[float, float], target: tuple[float, float], dt: float, tau: float = TAU_S
           ) -> tuple[float, float]:
    if dt <= 0:
        return cur
    a = 1.0 - math.exp(-min(dt, 0.25) / tau)  # dt limitado: após pausa longa não há salto
    return cur[0] + (target[0] - cur[0]) * a, cur[1] + (target[1] - cur[1]) * a
