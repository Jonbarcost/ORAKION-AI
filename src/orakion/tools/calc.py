"""Calculadora exata e segura (ferramenta `calcular`).

Avalia expressões aritméticas com inteiros de precisão arbitrária e frações exatas, sem `eval`: só os nós da
árvore sintática permitidos abaixo. Inclui funções para a semântica de C e de registradores, que é onde os modelos
mais erram:

- `cdiv(a, b)` / `cmod(a, b)`: divisão e resto de C (truncam em direção a zero);
- `u8 u16 u32 u64` / `s8 s16 s32 s64`: reinterpretação em N bits sem e com sinal;
- `hi32(x)`, `lo32(x)`: metades de um produto de 64 bits (o que `mul` deixa em EDX e EAX);
- `sar(x, n, bits)`: deslocamento aritmético; `shr(x, n, bits)`: lógico;
- `hex(x)`, `bin(x)`, `popcount(x)`.

Sem acesso a arquivos, rede ou atributos; limites de tamanho evitam travar o PC com números gigantes.
"""

from __future__ import annotations

import ast
import math
import operator
from fractions import Fraction

MAX_INT_BITS = 4096
MAX_EXPR_CHARS = 2000


class CalcError(ValueError):
    pass


def _bits(n: int, x: int) -> int:
    return x & ((1 << n) - 1)


def _signed(n: int, x: int) -> int:
    x = _bits(n, x)
    return x - (1 << n) if x >> (n - 1) else x


def _cdiv(a, b):
    if b == 0:
        raise CalcError("divisão por zero")
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _cmod(a, b):
    return a - _cdiv(a, b) * b


def _sar(x: int, n: int, bits: int = 32) -> int:
    return _bits(bits, _signed(bits, x) >> n)


def _shr(x: int, n: int, bits: int = 32) -> int:
    return _bits(bits, x) >> n


FUNCS = {
    "abs": abs, "min": min, "max": max, "pow": pow, "round": round,
    "floor": math.floor, "ceil": math.ceil, "sqrt": math.sqrt, "gcd": math.gcd, "log2": math.log2,
    "cdiv": _cdiv, "cmod": _cmod, "sar": _sar, "shr": _shr,
    "u8": lambda x: _bits(8, x), "u16": lambda x: _bits(16, x), "u32": lambda x: _bits(32, x),
    "u64": lambda x: _bits(64, x), "s8": lambda x: _signed(8, x), "s16": lambda x: _signed(16, x),
    "s32": lambda x: _signed(32, x), "s64": lambda x: _signed(64, x),
    "hi32": lambda x: _bits(32, x >> 32), "lo32": lambda x: _bits(32, x),
    "hex": hex, "bin": bin, "popcount": lambda x: bin(_bits(64, x) if x < 0 else x).count("1"),
    "frac": Fraction, "int": int,
}

BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.LShift: operator.lshift,
    ast.RShift: operator.rshift, ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor,
}
UNOPS = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert, ast.Not: operator.not_}
CMPOPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
          ast.Gt: operator.gt, ast.GtE: operator.ge}


def _check(v):
    if isinstance(v, int) and v.bit_length() > MAX_INT_BITS:
        raise CalcError(f"número grande demais (mais de {MAX_INT_BITS} bits)")
    return v


def _ev(node):
    if isinstance(node, ast.Expression):
        return _ev(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in BINOPS:
        a, b = _ev(node.left), _ev(node.right)
        if isinstance(node.op, ast.Pow) and isinstance(b, int) and abs(b) > 10000:
            raise CalcError("expoente grande demais")
        if isinstance(node.op, (ast.LShift,)) and isinstance(b, int) and b > MAX_INT_BITS:
            raise CalcError("deslocamento grande demais")
        if isinstance(node.op, ast.Div) and isinstance(a, int) and isinstance(b, int):
            if b == 0:
                raise CalcError("divisão por zero")
            r = Fraction(a, b)
            return r.numerator if r.denominator == 1 else r
        try:
            return _check(BINOPS[type(node.op)](a, b))
        except ZeroDivisionError as e:
            raise CalcError("divisão por zero") from e
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNOPS:
        return UNOPS[type(node.op)](_ev(node.operand))
    if isinstance(node, ast.Compare) and all(type(o) in CMPOPS for o in node.ops):
        left = _ev(node.left)
        for op, right_node in zip(node.ops, node.comparators, strict=True):
            right = _ev(right_node)
            if not CMPOPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
        return _check(FUNCS[node.func.id](*[_ev(a) for a in node.args]))
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_ev(e) for e in node.elts]
    raise CalcError(f"expressão não permitida: {ast.dump(node)[:80]}")


def calculate(expression: str) -> dict:
    """Avalia uma ou várias expressões (separadas por ';'). Devolve valores em decimal e hexadecimal."""
    expr = (expression or "").strip()
    if not expr:
        raise CalcError("expressão vazia")
    if len(expr) > MAX_EXPR_CHARS:
        raise CalcError("expressão longa demais")
    results = []
    for part in [p.strip() for p in expr.split(";") if p.strip()]:
        try:
            tree = ast.parse(part, mode="eval")
        except SyntaxError as e:
            raise CalcError(f"sintaxe inválida em {part!r}") from e
        v = _ev(tree)
        item = {"expr": part, "value": str(v)}
        if isinstance(v, int) and not isinstance(v, bool):
            item["hex"] = hex(v)
        elif isinstance(v, Fraction):
            item["decimal"] = f"{float(v):.12g}"
        results.append(item)
    return {"results": results}
