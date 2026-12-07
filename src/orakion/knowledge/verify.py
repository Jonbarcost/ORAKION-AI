"""Verificação independente (determinística) de citações em respostas fundamentadas em documentos.

Não usa o modelo que gerou a resposta: confere rótulos [D#] contra os fragmentos realmente fornecidos e
mede a sobreposição lexical entre a frase citante e o fragmento. Isso detecta citações inventadas e
citações sem relação; não prova veracidade semântica (limitação declarada).
"""

from __future__ import annotations

import re

from orakion.knowledge.textquery import matched_terms, terms

_CIT = re.compile(r"\[(D\d+)(?:\s*[,;]\s*(D\d+))*\]")
_LABEL = re.compile(r"D\d+")


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def verify_citations(answer: str, provided: dict[str, str]) -> dict:
    """provided: rótulo → conteúdo do fragmento. Retorna relatório com status ok|warn|fail."""
    used: list[str] = []
    invalid: list[str] = []
    weak: list[dict] = []
    for sent in _sentences(answer):
        labels = [lab for m in _CIT.finditer(sent) for lab in _LABEL.findall(m.group(0))]
        for lab in labels:
            if lab not in provided:
                invalid.append(lab)
                continue
            used.append(lab)
            ts = terms(_CIT.sub("", sent))
            if len(ts) >= 3 and matched_terms(ts, provided[lab]) == 0:
                weak.append({"label": lab, "sentence": sent.strip()[:200]})
    status = "fail" if invalid else ("warn" if weak or (provided and not used) else "ok")
    return {"status": status, "cited": sorted(set(used)), "invalid": sorted(set(invalid)), "weak": weak,
            "uncited_answer": bool(provided) and not used}
