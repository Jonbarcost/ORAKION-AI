"""Detecção de pedidos EXPLÍCITOS de memorização na conversa ("lembre que…", "memorize:…", "correção:…").

Só o que o próprio usuário pede é memorizado diretamente. Nada do que a IA responde é guardado automaticamente.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TEACH = re.compile(
    r"^\s*(?:por favor,?\s*)?(?:lembre(?:-se)?|memorize|guarde|anote|registre|aprenda)"
    r"(?:\s+(?:de\s+)?que|\s*:|\s+isto\s*:|\s+isso\s*:)\s*(?P<body>.+)$", re.I | re.S)
_CORRECT = re.compile(r"^\s*(?:corre[cç][aã]o|corrija(?:\s+a\s+mem[oó]ria)?)\s*:\s*(?P<body>.+)$", re.I | re.S)
_PREF = re.compile(r"^\s*(?:prefiro|eu prefiro|sempre)\b", re.I)
_PROC = re.compile(r"^\s*(?:para|pra)\s+.+?,\s*(?:primeiro|use|execute|faça)\b|\b(?:passo a passo|procedimento)\b",
                   re.I)


@dataclass
class TeachIntent:
    content: str
    kind: str
    correction: bool


def detect(text: str) -> TeachIntent | None:
    m = _CORRECT.match(text or "")
    if m:
        return TeachIntent("correção: " + m.group("body").strip(), "fact", True)
    m = _TEACH.match(text or "")
    if not m:
        return None
    body = m.group("body").strip().rstrip(".") + "."
    if len(body) < 4:
        return None
    kind = "preference" if _PREF.match(body) else ("procedure" if _PROC.search(body) else "fact")
    return TeachIntent(body, kind, False)
