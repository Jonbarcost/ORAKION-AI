"""Classificador determinístico de tarefas (sem LLM): tipo, complexidade e necessidade de raciocínio.

Determinístico de propósito: barato, auditável e testável. Refinamento por métricas do LAB é planejado.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_CODE = re.compile(r"```|\bdef |\bclass |\bfunction\b|\bSELECT\b|\bimport |#include|\bpython\b|\bjavascript\b|"
                   r"\bbash\b|\bsql\b|\bregex\b|\bc[óo]digo\b|\bfun[çc][ãa]o\b|\bscript\b|\bbug\b|\bcompil", re.I)
_MATH = re.compile(r"\d+\s*[-+*/×÷^%]\s*\d+|\bcalcul|\bquant[oa]s?\b.*\?|\bprove\b|\bdemonstr|\bequa[çc]|"
                   r"\bprobabil|\bporcent|\blógic|\bdeduz", re.I)
_PLAN = re.compile(r"\bplan(o|eje|ejamento)\b|\bcronograma\b|\betapas\b|\bpasso a passo\b|\bestrat[ée]gia\b|"
                   r"\bmigra[çc][ãa]o\b|\bimplanta|\bprioriz", re.I)
_DOC = re.compile(r"\[DOC|\bdocumento\b|\bmanual\b|\bcontrato\b|\bresum(a|o|ir)\b|\btrecho\b|\bconforme o texto",
                  re.I)
_DEEP = re.compile(r"\banalis|\bcompar|\bavali|\bdiagnost|\bcausa[- ]raiz|\bpor que\b|\bjustifi|\btrade-?off|"
                   r"\barquitetura\b|\bhipótes", re.I)


@dataclass
class TaskProfile:
    task_type: str  # general | code | reasoning | planning | document | vision
    complexity: str  # low | medium | high
    needs_thinking: bool
    signals: list[str] = field(default_factory=list)


def classify(text: str, mode: str = "equilibrado", has_images: bool = False, history_chars: int = 0) -> TaskProfile:
    signals: list[str] = []
    if has_images:
        t = "vision"
        signals.append("imagem anexada")
    elif _CODE.search(text):
        t = "code"
        signals.append("código")
    elif _DOC.search(text) and len(text) > 600:
        t = "document"
        signals.append("documento longo")
    elif _PLAN.search(text):
        t = "planning"
        signals.append("planejamento")
    elif _MATH.search(text):
        t = "reasoning"
        signals.append("cálculo/lógica")
    else:
        t = "general"
    score = 0
    if len(text) > 400:
        score += 1
        signals.append("entrada longa")
    if len(text) > 2000 or history_chars > 8000:
        score += 1
    if _DEEP.search(text):
        score += 1
        signals.append("análise")
    if text.count("?") >= 2 or len(re.findall(r"(?m)^\s*(\d+[.)]|[-*])\s", text)) >= 3:
        score += 1
        signals.append("múltiplas partes")
    if t in ("code", "reasoning", "planning"):
        score += 1
    complexity = "high" if score >= 3 else "medium" if score >= 1 else "low"
    if mode == "instantaneo":
        thinking = False
    elif mode == "profundo":
        thinking = True
    else:
        thinking = complexity == "high" or (complexity == "medium" and (
            t in ("reasoning", "code", "planning") or "análise" in signals))
    return TaskProfile(t, complexity, thinking, signals)
