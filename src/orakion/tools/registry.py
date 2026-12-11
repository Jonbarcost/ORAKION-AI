"""Registro das ferramentas que o modelo pode chamar (ADR-0016).

Regras:
- A execução acontece SEMPRE fora do modelo, aqui, com entrada validada e tempo limitado.
- Nesta etapa só há ferramentas de leitura e cálculo (nível 0): não alteram nada no computador.
- O resultado volta ao modelo como texto JSON truncado; o modelo deve basear a conclusão nele.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass

from orakion.tools.calc import CalcError, calculate
from orakion.tools.x86sim import SimError, simulate

MAX_RESULT_CHARS = 6000
TOOL_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., dict]
    level: int = 0  # 0 = leitura/cálculo; níveis de ação ficam na ADR-0014/0015

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}


def _calc(expression: str) -> dict:
    return calculate(expression)


def _sim(code: str, registers: dict | None = None, memory: list | None = None) -> dict:
    r = simulate(code, registers or {}, memory or [])
    if len(r["trace"]) > 60:  # rastro resumido para não estourar o contexto do modelo
        r["trace"] = r["trace"][:30] + [{"...": f"{len(r['trace']) - 60} passos omitidos"}] + r["trace"][-30:]
    return r


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("calcular",
         "Calcula expressões com inteiros exatos. Use para QUALQUER conta antes de afirmar um número. Aceita "
         "+ - * / // % ** << >> & | ^ ~, hexadecimal (0x..), várias expressões separadas por ';' e as funções: "
         "cdiv(a,b) e cmod(a,b) (divisão e resto de C), u32(x) s32(x) u64(x) s64(x) u8 s8 u16 s16 "
         "(reinterpretar em N bits), hi32(x) lo32(x), sar(x,n,bits) shr(x,n,bits), popcount(x), hex(x), bin(x).",
         {"type": "object", "properties": {"expression": {"type": "string",
                                                          "description": "ex.: hi32(17*0xAAAAAAAB)>>2; cmod(-17,5)"}},
          "required": ["expression"]}, _calc),
    Tool("simular_x86",
         "Executa um trecho de assembly x86-64 (sintaxe Intel) com valores concretos e devolve EAX/RAX, "
         "registradores, flags e o rastro. Use para CONFERIR o que uma rotina faz antes de concluir; simule "
         "também casos de borda (0, negativo, mínimo, máximo).",
         {"type": "object", "properties": {
             "code": {"type": "string", "description": "as instruções, uma por linha; rótulos como '.L:'"},
             "registers": {"type": "object", "description": "valores iniciais, ex.: {\"edi\": -7, \"esi\": 5}"},
             "memory": {"type": "array", "description": "blocos de memória: [{\"address\": 4096, \"text\": \"ab\"}] "
                                                         "ou [{\"address\": 4096, \"hex\": \"61 62 00\"}]",
                        "items": {"type": "object"}}},
          "required": ["code"]}, _sim),
]}


def schemas() -> list[dict]:
    return [t.schema() for t in TOOLS.values()]


def execute(name: str, arguments: str | dict | None) -> dict:
    """Executa uma chamada de ferramenta e devolve {ok, result | error} (nunca levanta exceção)."""
    tool = TOOLS.get(name)
    if tool is None:
        return {"ok": False, "error": f"ferramenta desconhecida: {name}. Disponíveis: {', '.join(TOOLS)}"}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) and arguments.strip() else (arguments or {})
        if not isinstance(args, dict):
            raise ValueError("os argumentos precisam ser um objeto JSON")
    except ValueError as e:
        return {"ok": False, "error": f"argumentos inválidos: {e}"}
    out: dict = {}

    def run():
        try:
            out["result"] = tool.handler(**args)
        except (CalcError, SimError) as e:
            out["error"] = str(e)
        except TypeError as e:
            out["error"] = f"parâmetros inválidos para {name}: {e}"
        except Exception as e:  # noqa: BLE001 - erro da ferramenta volta ao modelo como texto
            out["error"] = f"{type(e).__name__}: {e}"

    th = threading.Thread(target=run, daemon=True, name=f"tool-{name}")
    th.start()
    th.join(TOOL_TIMEOUT_S)
    if th.is_alive():
        return {"ok": False, "error": f"a ferramenta {name} passou de {TOOL_TIMEOUT_S:.0f} s"}
    if "error" in out:
        return {"ok": False, "error": out["error"]}
    return {"ok": True, "result": out["result"]}


def result_text(res: dict) -> str:
    txt = json.dumps(res, ensure_ascii=False, default=str)
    if len(txt) > MAX_RESULT_CHARS:
        txt = txt[:MAX_RESULT_CHARS] + '…"(resultado truncado)"'
    return txt
