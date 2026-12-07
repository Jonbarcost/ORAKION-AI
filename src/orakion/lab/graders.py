"""Verificadores determinísticos do ORAKION LAB (sem LLM-como-juiz)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass

PT_WORDS = {"de", "que", "e", "o", "a", "do", "da", "em", "um", "uma", "para", "é", "com", "não", "os", "as", "no",
            "na", "por", "mais", "se", "dos", "das", "ao", "ou", "seu", "sua", "rede", "são"}
EN_WORDS = {"the", "of", "and", "to", "a", "in", "is", "that", "for", "it", "with", "as", "on", "are", "this",
            "be", "by", "or", "an", "network"}


@dataclass
class Outcome:
    passed: bool
    detail: str


def _parse_number(tok: str) -> float | None:
    t = tok.strip().rstrip(".")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def final_answer(text: str) -> str | None:
    m = re.findall(r"(?i)resposta\s*(?:final)?\s*[:：]\s*\**\s*([^\n]+)", text)
    return m[-1].strip().strip("*") if m else None


def _num_check(text, c) -> Outcome:
    fa = final_answer(text)
    pool = fa if fa is not None else text
    nums = re.findall(r"-?\d[\d.,]*", pool)
    if not nums:
        return Outcome(False, "nenhum número encontrado")
    val = _parse_number(nums[0] if fa is not None else nums[-1])
    ok = val is not None and abs(val - c["value"]) <= c.get("tol", 0)
    return Outcome(ok, f"obtido={val} esperado={c['value']} ({'Resposta:' if fa is not None else 'último número'})")


def _extract_code(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    return max(blocks, key=len) if blocks else text


_HARNESS = r"""
import json, sys
sys.setrecursionlimit(10000)
ns = {}
exec(open(sys.argv[1], encoding="utf-8").read(), ns)
fn = ns[sys.argv[2]]
cases = json.loads(open(sys.argv[3], encoding="utf-8").read())
res = []
for args, expected in cases:
    try:
        got = fn(*args)
        if isinstance(expected, list) and isinstance(got, tuple):
            got = list(got)
        res.append([got == expected, repr(got)[:80]])
    except Exception as e:
        res.append([False, type(e).__name__ + ": " + str(e)[:60]])
print(json.dumps(res))
"""


def _limits():  # pragma: no cover - executado no processo filho
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024**2, 1024**2))


def _python_check(text, c) -> Outcome:
    """Executa o código gerado em processo isolado (python -I, limites de CPU/memória, diretório temporário,
    ambiente vazio). Na avaliação oficial o LAB roda dentro de namespace sem rede."""
    code = _extract_code(text)
    with tempfile.TemporaryDirectory() as d:
        paths = [os.path.join(d, n) for n in ("cand.py", "harness.py", "cases.json")]
        for p, content in zip(paths, (code, _HARNESS, json.dumps(c["tests"])), strict=True):
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
        try:
            r = subprocess.run([sys.executable, "-I", paths[1], paths[0], c["function"], paths[2]], cwd=d,
                               capture_output=True, text=True, timeout=15, env={"PATH": "/usr/bin:/bin"},
                               preexec_fn=_limits if os.name == "posix" else None)
        except subprocess.TimeoutExpired:
            return Outcome(False, "timeout na execução")
        if r.returncode != 0:
            return Outcome(False, "erro: " + (r.stderr.strip().splitlines() or ["?"])[-1][:120])
        try:
            res = json.loads(r.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            return Outcome(False, "saída do harness inválida")
        passed = sum(1 for ok, _ in res if ok)
        return Outcome(passed == len(res), f"{passed}/{len(res)} testes; falhas={[g for ok, g in res if not ok][:3]}")


def _json_check(text, c) -> Outcome:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return Outcome(False, "sem objeto JSON")
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        return Outcome(False, f"JSON inválido: {e}")
    bad = {k: obj.get(k) for k, v in c["expect"].items() if str(obj.get(k, "")).strip().lower() != str(v).lower()}
    return Outcome(not bad, f"divergências={bad}" if bad else "ok")


def _tool_calls(tool_calls, name):
    return [t for t in tool_calls if name == "*" or t.get("name") == name]


def _args_ok(call, patterns) -> bool:
    try:
        args = json.loads(call.get("arguments") or "{}")
    except json.JSONDecodeError:
        return False
    return all(re.fullmatch(p, str(args.get(k, ""))) for k, p in (patterns or {}).items())


GRADER_VERSION = "1.1"  # 1.1: normalização de hífens/espaços Unicode antes das verificações

_UNI = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"}
                     | {c: " " for c in "\u00a0\u2007\u202f\u2009\u200a"})


def normalize(text: str) -> str:
    """Hífens e espaços tipográficos viram ASCII: 'DOC‑1' (U+2011) não pode reprovar uma citação correta."""
    return text.translate(_UNI)


def grade(check: dict, text: str, tool_calls: list[dict]) -> Outcome:
    t = check["type"]
    if t == "python":  # código é avaliado como foi escrito (normalizar mudaria a semântica)
        return _python_check(text, check)
    text = normalize(text)
    if t == "regex_all":
        miss = [p for p in check["patterns"] if not re.search(p, text)]
        return Outcome(not miss, f"ausentes={miss}" if miss else "ok")
    if t == "regex_any":
        ok = any(re.search(p, text) for p in check["patterns"])
        return Outcome(ok, "ok" if ok else "nenhum padrão encontrado")
    if t == "regex_none":
        hit = [p for p in check["patterns"] if re.search(p, text, re.M)]
        return Outcome(not hit, f"proibidos encontrados={hit}" if hit else "ok")
    if t == "number":
        return _num_check(text, check)
    if t == "final_answer":
        fa = final_answer(text) or (text.strip().splitlines() or [""])[-1]
        ok = bool(re.search(check["pattern"], fa))
        return Outcome(ok, f"resposta final={fa[:60]!r}")
    if t == "max_words":
        n = len(text.split())
        return Outcome(n <= check["n"], f"{n} palavras (máx {check['n']})")
    if t == "list_count":
        line = next((ln for ln in text.strip().splitlines() if ln.strip()), "")
        items = [i for i in line.split(check["sep"]) if i.strip()]
        return Outcome(len(items) == check["n"], f"{len(items)} itens")
    if t == "numbered_steps":
        n = len(re.findall(r"(?m)^\s*(?:\*\*)?(?:etapa\s*)?\d+[.)\-:]", text, re.I))
        return Outcome(check["min"] <= n <= check["max"], f"{n} etapas")
    if t == "portuguese":
        w = re.findall(r"[a-zà-ú]+", text.lower())
        pt, en = sum(x in PT_WORDS for x in w), sum(x in EN_WORDS for x in w)
        return Outcome(pt > en, f"pt={pt} en={en}")
    if t == "json":
        return _json_check(text, check)
    if t == "tool_call":
        calls = _tool_calls(tool_calls, check["name"])
        ok = any(_args_ok(c, check.get("args")) for c in calls)
        return Outcome(ok, f"chamadas={[(c['name'], c['arguments']) for c in tool_calls]}")
    if t == "no_tool_call":
        calls = _tool_calls(tool_calls, check["name"])
        bad = [(c["name"], c["arguments"]) for c in calls]
        return Outcome(not calls, f"chamadas indevidas={bad}" if calls else "ok")
    if t == "tool_call_or_text":
        ok = bool(_tool_calls(tool_calls, check["name"])) or bool(re.search(check["text"], text))
        return Outcome(ok, "ok" if ok else "nem ferramenta nem resposta correta")
    raise ValueError(f"verificador desconhecido: {t}")
