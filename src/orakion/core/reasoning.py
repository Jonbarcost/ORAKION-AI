"""Orçamento de raciocínio: impede que o modelo gaste toda a geração pensando sem entregar resposta.

Regras (ADR-0012):
- O limite total de tokens do modo é dividido em ORÇAMENTO DE RACIOCÍNIO e RESERVA PARA A RESPOSTA.
- O raciocínio também tem um TEMPO máximo, adaptado à velocidade medida do modelo neste computador.
- Se o raciocínio estourar (tokens ou tempo) antes de qualquer resposta, o fluxo é interrompido e uma segunda
  passada SEM raciocínio (Qwen: enable_thinking=false; gpt-oss: esforço baixo) produz uma resposta RESUMIDA,
  usando as notas parciais do raciocínio como contexto. A resposta é marcada como resumida.
- Se a resposta acabar por limite de tokens ou de tempo, ela é marcada como INCOMPLETA.
- O cancelamento do usuário continua imediato nas duas passadas.

O texto do raciocínio nunca é exibido nem persistido; só a contagem e o estado.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

# fração mínima do limite total sempre reservada à resposta
MIN_ANSWER_RESERVE = 512
# tempo máximo de raciocínio por modo (teto) — Profundo pensa mais, mas não espera indefinidamente
REASONING_TIME_CAP_S = {"instantaneo": 30.0, "equilibrado": 240.0, "profundo": 600.0}
# folga sobre o tempo estimado (tokens ÷ velocidade medida)
TIME_SLACK = 1.5
# quanto das notas de raciocínio volta ao modelo na passada de síntese
NOTES_CHARS = 2400
CHARS_PER_TOKEN = 3.5


@dataclass(frozen=True)
class ReasoningBudget:
    total_tokens: int
    reasoning_tokens: int
    answer_reserve: int
    reasoning_time_s: float
    total_time_s: float

    def to_dict(self) -> dict:
        return {"total_tokens": self.total_tokens, "reasoning_tokens": self.reasoning_tokens,
                "answer_reserve": self.answer_reserve, "reasoning_time_s": round(self.reasoning_time_s, 1),
                "total_time_s": round(self.total_time_s, 1)}


def plan_budget(mode_key: str, total_tokens: int, answer_tokens: int, total_time_s: float,
                tokens_per_s: float | None = None) -> ReasoningBudget:
    """Divide o limite total entre raciocínio e resposta e define o tempo máximo de raciocínio.

    `answer_tokens` é o limite de resposta do modo sem raciocínio; a reserva nunca é menor que ele nem que
    MIN_ANSWER_RESERVE, e nunca maior que metade do total. Com a velocidade medida, o tempo de raciocínio é o
    necessário para o orçamento de tokens (com folga), limitado ao teto do modo e a 60% do tempo total.
    """
    reserve = max(MIN_ANSWER_RESERVE, answer_tokens)
    reserve = min(reserve, max(total_tokens // 2, 1))
    reasoning = max(total_tokens - reserve, 0)
    cap = min(REASONING_TIME_CAP_S.get(mode_key, 240.0), 0.6 * total_time_s)
    if tokens_per_s and tokens_per_s > 0:
        cap = min(cap, max(20.0, TIME_SLACK * reasoning / tokens_per_s))
    return ReasoningBudget(total_tokens, reasoning, reserve, cap, total_time_s)


class ReasoningMeter:
    """Acompanha o raciocínio durante o streaming e decide quando ele estourou o orçamento."""

    def __init__(self, budget: ReasoningBudget, clock=time.monotonic):
        self.budget = budget
        self._clock = clock
        self.started = clock()
        self.events = 0
        self.chars = 0
        self._notes: list[str] = []
        self._notes_len = 0
        self.exceeded: str | None = None  # "tokens" | "time"
        self.ended: float | None = None  # fim do raciocínio (estouro ou início da resposta)

    @property
    def tokens(self) -> int:
        # llama-server envia ~1 token por evento; caracteres/3,5 cobre trechos agrupados
        return max(self.events, int(self.chars / CHARS_PER_TOKEN))

    def elapsed(self) -> float:
        return (self.ended if self.ended is not None else self._clock()) - self.started

    def stop(self) -> None:
        if self.ended is None:
            self.ended = self._clock()

    def observe(self, text: str) -> bool:
        """Registra um trecho de raciocínio. Retorna True quando o orçamento foi excedido."""
        self.events += 1
        self.chars += len(text)
        self._notes.append(text)
        self._notes_len += len(text)
        if self._notes_len > 4 * NOTES_CHARS:  # mantém só o necessário para as notas (início + fim)
            joined = "".join(self._notes)
            self._notes = [joined[:NOTES_CHARS // 3], joined[-(2 * NOTES_CHARS):]]
            self._notes_len = sum(map(len, self._notes))
        if self.tokens >= self.budget.reasoning_tokens:
            self.exceeded = "tokens"
        elif self.elapsed() >= self.budget.reasoning_time_s:
            self.exceeded = "time"
        if self.exceeded:
            self.stop()
        return self.exceeded is not None

    def check_time(self) -> bool:
        if self.exceeded is None and self.elapsed() >= self.budget.reasoning_time_s:
            self.exceeded = "time"
        return self.exceeded is not None

    def notes(self) -> str:
        """Início e fim do raciocínio parcial (para a passada de síntese; nunca exibido ao usuário)."""
        joined = "".join(self._notes).strip()
        if len(joined) <= NOTES_CHARS:
            return joined
        head = joined[: NOTES_CHARS // 3]
        tail = joined[-(2 * NOTES_CHARS // 3):]
        return f"{head}\n[…]\n{tail}"


def synthesis_instruction(notes: str, reason: str) -> str:
    why = "o tempo" if reason == "time" else "o limite"
    base = (f"Sua análise interna atingiu {why} reservado ao raciocínio. Agora responda DIRETAMENTE ao usuário, "
            "sem raciocinar de novo, de forma resumida e objetiva. Se a análise não permitir concluir com "
            "segurança, diga isso claramente e indique o que falta verificar.")
    if notes:
        base += f"\n\nNotas parciais da sua análise (não as repita literalmente):\n{notes}"
    return base


NOTICE_SUMMARIZED = ("Raciocínio interrompido por exceder o orçamento ({why}); a resposta abaixo foi gerada de forma "
                     "resumida, sem a análise completa.")
NOTICE_INCOMPLETE = "Resposta incompleta: {why}."
