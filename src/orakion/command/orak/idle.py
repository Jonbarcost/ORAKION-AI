"""Vida ociosa do ORAK (pedido do proprietário, 2026-12-11; emenda a ADR-0009 pela ADR-0017).

Quando o sistema está em repouso, o ORAK faz, sozinho e de tempos em tempos, pequenas cenas: olha para cima,
cochila, gira o corpo, gira a cabeça 360°, faz uma brincadeira, sobe pela tela e muda de fisionomia (alegre,
triste, bravo, surpreso). Não há botão para ligar ou desligar.

Regras que continuam valendo:
- as cenas só acontecem em REPOUSO; qualquer evento real do sistema (processando, analisando, aviso) interrompe
  a cena na hora e o ORAK volta a mostrar o estado real;
- a arte aprovada não muda: as cenas só transformam (movem, giram, espelham) as camadas existentes;
- sem balões nem texto automático.

Este módulo é puro (sem Qt): o diretor escolhe a cena e `params` diz como desenhar cada quadro.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

# nome -> (duração em s, peso no sorteio)
SCENES: dict[str, tuple[float, int]] = {
    "olhar_cima": (3.5, 3),
    "cochilo": (9.0, 2),
    "giro": (1.6, 2),
    "giro_cabeca": (1.8, 2),
    "brincadeira": (1.4, 2),
    "subir": (5.0, 1),
    "alegre": (3.0, 2),
    "triste": (3.0, 1),
    "bravo": (2.6, 1),
    "surpreso": (2.2, 1),
}
GAP_S = (7.0, 16.0)  # intervalo de calma entre cenas
FIRST_GAP_S = 5.0


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def bell(x: float, edge: float = 0.2) -> float:
    """0 → 1 → 0 ao longo da cena, com subida e descida suaves nas bordas."""
    if x <= 0 or x >= 1:
        return 0.0
    return ease(x / edge) if x < edge else ease((1 - x) / edge) if x > 1 - edge else 1.0


@dataclass
class Scene:
    name: str
    start: float
    duration: float

    def phase(self, t: float) -> float:
        return min(1.0, max(0.0, (t - self.start) / self.duration))

    def done(self, t: float) -> bool:
        return t >= self.start + self.duration


class IdleDirector:
    def __init__(self, seed: int | None = None, *, gap: tuple[float, float] = GAP_S, first: float = FIRST_GAP_S,
                 exclude: frozenset[str] = frozenset()):
        self.rng = random.Random(seed)  # noqa: S311 - só sorteio de animação
        self.scene: Scene | None = None
        self.gap = gap
        self.next_at = first
        self.names = [n for n in SCENES if n not in exclude]
        self._last = ""

    def update(self, t: float, idle: bool) -> Scene | None:
        """Chamado a cada quadro. Fora do repouso, cancela a cena e adia a próxima."""
        if not idle:
            self.scene = None
            self.next_at = max(self.next_at, t + self.gap[0])
            return None
        if self.scene and self.scene.done(t):
            self.scene = None
            self.next_at = t + self.rng.uniform(*self.gap)
        if self.scene is None and t >= self.next_at:
            names = [n for n in self.names if n != self._last]
            name = self.rng.choices(names, weights=[SCENES[n][1] for n in names])[0]
            self._last = name
            self.scene = Scene(name, t, SCENES[name][0])
        return self.scene

    def force(self, name: str, t: float) -> Scene:
        """Inicia uma cena específica (testes e demonstração)."""
        self.scene = Scene(name, t, SCENES[name][0])
        self._last = name
        return self.scene


@dataclass
class Frame:
    dx: float = 0.0  # deslocamento em pixels da arte
    dy: float = 0.0
    rot: float = 0.0  # rotação do corpo inteiro, em graus
    scale_x: float = 1.0  # giro "3D": 1 → -1 → 1 (espelha ao passar de lado)
    head_rot: float = 0.0  # giro só da cabeça, em graus
    look: tuple[float, float] | None = None  # olhar forçado (pixels da arte)
    expression: str | None = None  # calm | helpful | sad | angry | surprised | sleep
    zzz: float = 0.0  # opacidade dos "z" do cochilo
    rise: float = 0.0  # 0..1: fração da subida pela tela (o widget é movido pela janela)


def params(scene: Scene | None, t: float) -> Frame:
    if scene is None:
        return Frame()
    x = scene.phase(t)
    b = bell(x)
    n = scene.name
    if n == "olhar_cima":
        return Frame(look=(2.0 * math.sin(x * math.pi * 2) * b, -8.0 * b), dy=-2.0 * b)
    if n == "cochilo":
        return Frame(expression="sleep" if 0.08 < x < 0.94 else None, dy=4.0 * b + math.sin(t * 1.1) * 3.0 * b,
                     rot=5.0 * b, zzz=b)
    if n == "giro":
        return Frame(scale_x=math.cos(2 * math.pi * ease(x)), dy=-6.0 * math.sin(math.pi * x))
    if n == "giro_cabeca":
        return Frame(head_rot=360.0 * ease(x))
    if n == "brincadeira":
        return Frame(rot=10.0 * math.sin(x * math.pi * 6) * (1 - x), dy=-10.0 * abs(math.sin(x * math.pi * 3))
                     * (1 - x), expression="helpful")
    if n == "subir":
        return Frame(rise=math.sin(math.pi * ease(x)), look=(0.0, -6.0 * b), expression="helpful" if x > 0.4 else None)
    expr = {"alegre": "helpful", "triste": "sad", "bravo": "angry", "surpreso": "surprised"}[n]
    extra = Frame(expression=expr if b > 0.05 else None)
    if n == "alegre":
        extra.dy = -3.0 * abs(math.sin(x * math.pi * 4)) * b
    elif n == "triste":
        extra.dy, extra.rot, extra.look = 3.0 * b, -3.0 * b, (0.0, 5.0 * b)
    elif n == "bravo":
        extra.dx = 1.2 * math.sin(t * 40) * b
    elif n == "surpreso":
        extra.dy = -5.0 * b
    return extra
