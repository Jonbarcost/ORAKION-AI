"""Gesto de apontar (pose GUIDING), sem Qt: geometria pura e animação testáveis no CI.

A aba lateral do manto (camada orak_pose_aba_*.png, recortada da arte aprovada) recebe uma transformação afim
de triângulo:
- raiz externa (ombro): fixa sob a gola;
- ponta: erguida até a direção do alvo (elevação limitada), num arco a partir da posição de repouso;
- raiz interna: desce ao longo do corpo, de modo que a bainha laranja penda da ponta de volta ao corpo, como um
  manto sobre um braço estendido.
Com progresso 0 o triângulo de destino é idêntico ao de origem, e a pose coincide pixel a pixel com a arte.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import cache
from importlib import resources

RAISE_S = 0.42  # duração para erguer
LOWER_S = 0.34  # duração para baixar
ELEV_MIN, ELEV_MAX = -6.0, 24.0  # graus acima da horizontal; acima disso a manga cruzaria o anel
ELEV_DEFAULT = 14.0
REACH_GAIN = 0.06  # a manga "estica" 6% ao apontar
BODY_ATTACH_LEFT = (106.0, 316.0)  # onde a bainha encontra o corpo com o braço erguido (lado esquerdo)
Pt = tuple[float, float]


@cache
def meta() -> dict:
    ref = resources.files("orakion.command") / "assets" / "orak" / "orak_pose.json"
    return json.loads(ref.read_text(encoding="utf-8"))


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def aim(pivot: Pt, target: Pt | None) -> tuple[str, float]:
    """Lado ('esq'/'dir') e elevação (graus) para apontar do ombro ao alvo, em coordenadas de tela."""
    if target is None:
        return "esq", ELEV_DEFAULT
    dx, dy = target[0] - pivot[0], target[1] - pivot[1]
    side = "esq" if dx <= 0 else "dir"
    elev = math.degrees(math.atan2(-dy, max(abs(dx), 1e-6)))
    return side, max(ELEV_MIN, min(ELEV_MAX, elev))


def triangles(side: str, progress: float, elev: float, m: dict | None = None) -> tuple[list[Pt], list[Pt]]:
    """Triângulo de origem (arte) e de destino para o progresso (0..1) e elevação dados."""
    m = m or meta()
    sm = m[side]
    va, vb, vt = (tuple(p) for p in sm["triangulo"])
    px, py = sm["pivo"]
    e = ease(progress)
    rest = math.atan2(vt[1] - py, vt[0] - px)
    r0 = math.hypot(vt[0] - px, vt[1] - py)
    goal = math.radians(180.0 + elev) if side == "esq" else math.radians(-elev)
    delta = (goal - rest + math.pi) % (2 * math.pi) - math.pi  # caminho curto
    ang = rest + delta * e
    r = r0 * (1 + REACH_GAIN * e)
    vt2 = (px + r * math.cos(ang), py + r * math.sin(ang))
    attach = BODY_ATTACH_LEFT if side == "esq" else (2 * m["eixo_simetria_x"] - BODY_ATTACH_LEFT[0],
                                                      BODY_ATTACH_LEFT[1])
    vb2 = (vb[0] + (attach[0] - vb[0]) * e, vb[1] + (attach[1] - vb[1]) * e)
    return [va, vb, vt], [va, vb2, vt2]


def affine(src: list[Pt], dst: list[Pt]) -> tuple[float, float, float, float, float, float]:
    """Afim que leva src→dst: x' = a·x + c·y + e ; y' = b·x + d·y + f (ordem de QTransform(m11,m12,m21,m22,dx,dy))."""
    (x1, y1), (x2, y2), (x3, y3) = src
    det = x1 * (y2 - y3) - y1 * (x2 - x3) + (x2 * y3 - x3 * y2)
    if abs(det) < 1e-9:
        raise ValueError("triângulo degenerado")

    def solve(v1, v2, v3):
        a = (v1 * (y2 - y3) - y1 * (v2 - v3) + (v2 * y3 - v3 * y2)) / det
        b = (x1 * (v2 - v3) - v1 * (x2 - x3) + (x2 * v3 - x3 * v2)) / det
        c = (x1 * (y2 * v3 - y3 * v2) - y1 * (x2 * v3 - x3 * v2) + v1 * (x2 * y3 - x3 * y2)) / det
        return a, b, c

    ax, cx, ex = solve(dst[0][0], dst[1][0], dst[2][0])
    bx, dy_, fy = solve(dst[0][1], dst[1][1], dst[2][1])
    return ax, bx, cx, dy_, ex, fy


@dataclass
class PoseAnimator:
    """Progresso do gesto e elevação suavizada. Troca de lado: baixa primeiro, depois ergue do outro lado."""

    side: str = "esq"
    progress: float = 0.0
    elev: float = ELEV_DEFAULT
    goal_on: bool = False
    goal_side: str = "esq"
    goal_elev: float = ELEV_DEFAULT

    def set_goal(self, on: bool, side: str | None = None, elev: float | None = None) -> None:
        self.goal_on = on
        if side is not None:
            self.goal_side = side
        if elev is not None:
            self.goal_elev = max(ELEV_MIN, min(ELEV_MAX, elev))
        if self.progress == 0.0:
            self.side = self.goal_side
            self.elev = self.goal_elev

    def step(self, dt: float, *, instant: bool = False) -> None:
        dt = max(0.0, min(dt, 0.25))
        want = 1.0 if (self.goal_on and self.side == self.goal_side) else 0.0
        if instant:
            self.side, self.elev = self.goal_side, self.goal_elev
            self.progress = 1.0 if self.goal_on else 0.0
            return
        if self.progress < want:
            self.progress = min(want, self.progress + dt / RAISE_S)
        elif self.progress > want:
            self.progress = max(want, self.progress - dt / LOWER_S)
        if self.progress == 0.0:
            self.side = self.goal_side
        k = 1 - math.exp(-dt / 0.15)
        self.elev += (self.goal_elev - self.elev) * k

    @property
    def animating(self) -> bool:
        want = 1.0 if (self.goal_on and self.side == self.goal_side) else 0.0
        return abs(self.progress - want) > 1e-6 or abs(self.elev - self.goal_elev) > 0.05 or (
            self.goal_on and self.side != self.goal_side)
