"""Conversão de texto livre em consulta FTS5 segura (sem operadores injetados pelo usuário)."""

from __future__ import annotations

import re
import unicodedata

STOPWORDS = set("""
a à ao aos as às o os um uma uns umas de da das do dos dum duma em na nas no nos num numa por pela pelas pelo
pelos para pra com sem sob sobre entre até após e ou mas nem que se como quando onde qual quais quem cujo cuja
porque porquê pois já não sim mais menos muito muita muitos muitas pouco seu sua seus suas meu minha meus minhas
teu tua nosso nossa eles elas ele ela eu tu você vocês nós me te lhe nos vos isso isto aquilo esse essa este esta
aquele aquela ser é são foi era estar está estão ter tem têm há fazer faz pode deve qual tal cada todo toda todos
todas outro outra outros outras ainda também só apenas sobre the of and or to in is are for with what which how
diga explique responda segundo conforme documento documentos texto arquivo favor
""".split())


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


_SUFFIXES = ("amentos", "imentos", "amento", "imento", "acoes", "icoes", "idades", "mente", "idade", "ancia",
             "encia", "acao", "icao", "coes", "ados", "adas", "idos", "idas", "adores", "ores", "ador", "edor",
             "idor", "cao", "ado", "ada", "ido", "ida", "oes", "aes", "ais", "eis", "ora", "or", "ar", "er", "ir",
             "es", "os", "as", "o", "a", "e", "s")
MIN_STEM = 4


def stem(folded: str) -> str:
    """Radical leve para português (remoção de um sufixo comum, mantendo ≥ 4 caracteres).

    Usado com busca por prefixo no FTS5 e por substring na checagem de relevância: "operação" → "oper"
    casa com "opera"/"operador". Não é um lematizador completo (limitação declarada).
    """
    for suf in _SUFFIXES:
        if folded.endswith(suf) and len(folded) - len(suf) >= MIN_STEM:
            return folded[: -len(suf)]
    return folded


def terms(text: str, max_terms: int = 16) -> list[str]:
    """Radicais significativos (≥ 3 caracteres, sem stopwords), na ordem, sem repetição."""
    out: list[str] = []
    seen: set[str] = set()
    for w in re.findall(r"[\wÀ-ÿ]+", text.lower()):
        f = _fold(w)
        if len(f) < 3 or w in STOPWORDS or f in STOPWORDS:
            continue
        f = stem(f)
        if f in seen:
            continue
        seen.add(f)
        out.append(f)
        if len(out) >= max_terms:
            break
    return out


def fts_or_query(ts: list[str]) -> str:
    """Cada termo vira frase entre aspas (literal) com prefixo; termos ligados por OR."""
    return " OR ".join(f'"{t}"*' for t in ts)


def matched_terms(ts: list[str], text: str) -> int:
    folded = _fold(text)
    return sum(1 for t in ts if t in folded)
