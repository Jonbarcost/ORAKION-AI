"""Máquina de estados do ORAK.

O estado visual comunica PROGRESSO DO SISTEMA, não emoções nem consciência. Todas as transições vêm de eventos
reais do Core (os mesmos emitidos por ChatService.chat) ou de ações explícitas do usuário (abrir ajuda).

Prioridade quando há conflito: DISABLED > WARNING > PROCESSING > OBSERVING > GUIDING > SUCCESS > IDLE.
Eventos atrasados de tarefas que já não são a ativa são ignorados (concorrência/cancelamento).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class OrakState(StrEnum):
    IDLE = "idle"
    GUIDING = "guiding"
    OBSERVING = "observing"
    PROCESSING = "processing"
    SUCCESS = "success"
    WARNING = "warning"
    DISABLED = "disabled"


LABELS = {
    OrakState.IDLE: "Em repouso",
    OrakState.GUIDING: "Orientando",
    OrakState.OBSERVING: "Analisando o pedido",
    OrakState.PROCESSING: "Gerando resposta",
    OrakState.SUCCESS: "Resposta concluída",
    OrakState.WARNING: "Atenção",
    OrakState.DISABLED: "Desativado",
}

SUCCESS_HOLD_S = 1.8
WARNING_HOLD_S = 8.0


@dataclass
class Snapshot:
    state: OrakState
    detail: str  # texto acessível (leitor de tela / dica)
    task_id: str | None


class OrakStateMachine:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._task: str | None = None
        self._task_state: OrakState | None = None  # OBSERVING | PROCESSING enquanto houver tarefa ativa
        self._transient: tuple[OrakState, float, str] | None = None  # SUCCESS/WARNING com expiração
        self._guiding = False
        self._disabled = False
        self._detail = ""
        self.listeners: list[Callable[[Snapshot], None]] = []
        self._last: Snapshot | None = None

    # ------------------------------------------------------------------ consulta
    def snapshot(self) -> Snapshot:
        now = self.clock()
        if self._transient and now >= self._transient[1]:
            self._transient = None
        if self._disabled:
            return Snapshot(OrakState.DISABLED, "ORAK desativado", None)
        if self._transient and self._transient[0] == OrakState.WARNING:
            return Snapshot(OrakState.WARNING, self._transient[2], self._task)
        if self._task_state:
            return Snapshot(self._task_state, self._detail, self._task)
        if self._guiding:
            return Snapshot(OrakState.GUIDING, "Ajuda contextual aberta", None)
        if self._transient:
            return Snapshot(self._transient[0], self._transient[2], None)
        return Snapshot(OrakState.IDLE, "Em repouso", None)

    @property
    def state(self) -> OrakState:
        return self.snapshot().state

    def tick(self) -> None:
        """Chamar periodicamente (ou ao repintar) para expirar estados transitórios."""
        self._notify()

    def _notify(self) -> None:
        s = self.snapshot()
        if s != self._last:
            self._last = s
            for cb in list(self.listeners):
                cb(s)

    # ------------------------------------------------------------------ usuário
    def set_disabled(self, disabled: bool) -> None:
        self._disabled = disabled
        self._notify()

    def set_guiding(self, on: bool) -> None:
        self._guiding = on
        self._notify()

    def acknowledge(self) -> None:
        """Usuário interagiu (ex.: clicou no ORAK): alertas já vistos voltam ao repouso."""
        if self._transient and self._transient[0] == OrakState.WARNING and not self._task_state:
            self._transient = None
        self._notify()

    def warn(self, text: str) -> None:
        """Falha real fora de uma tarefa de chat (ex.: verificação de integridade reprovada)."""
        self._transient = (OrakState.WARNING, self.clock() + WARNING_HOLD_S, text)
        self._notify()

    # ------------------------------------------------------------------ Core
    def on_core_event(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "task":
            self._task = ev.get("task_id")
            self._task_state = OrakState.OBSERVING
            self._detail = "Analisando o pedido e escolhendo o modelo"
            if self._transient and self._transient[0] == OrakState.SUCCESS:
                self._transient = None
            self._notify()
            return
        tid = ev.get("task_id")
        if self._task is None or (tid is not None and tid != self._task):
            return  # evento atrasado de outra tarefa: ignorado
        if t == "route":
            self._detail = f"Modelo escolhido: {ev.get('model')}"
        elif t == "status":
            self._task_state = OrakState.OBSERVING
            self._detail = ev.get("text") or "Preparando"
        elif t == "context":
            self._detail = "Consultando memória e documentos locais"
        elif t == "memory":
            self._detail = {"saved": "Memória registrada", "known": "Isso já estava na memória",
                            "corrected": "Memória corrigida", "pending": "Contradição: memória pendente de revisão",
                            "refused": "Memorização recusada (segredo)"}.get(ev.get("action"), "Memória")
        elif t == "notice" and ev.get("kind") in ("summarized", "incomplete"):
            self._detail = ("Raciocínio longo demais: respondendo de forma resumida" if ev["kind"] == "summarized"
                            else "Resposta incompleta (limite atingido)")
        elif t in ("reasoning", "delta"):
            self._task_state = OrakState.PROCESSING
            self._detail = "Gerando resposta" if t == "delta" else "Raciocinando antes de responder"
        elif t == "verification":
            if ev.get("status") == "fail":
                self._transient = (OrakState.WARNING, self.clock() + WARNING_HOLD_S,
                                   "Citação inválida detectada na resposta")
        elif t == "done":
            status = ev.get("status")
            self._task, self._task_state = None, None
            incomplete = (ev.get("metrics") or {}).get("incomplete")
            if status == "succeeded" and incomplete:
                self._transient = (OrakState.WARNING, self.clock() + WARNING_HOLD_S,
                                   "Resposta incompleta: limite de tempo ou de tokens atingido")
            elif status == "succeeded":
                if not (self._transient and self._transient[0] == OrakState.WARNING):
                    self._transient = (OrakState.SUCCESS, self.clock() + SUCCESS_HOLD_S, "Resposta concluída")
            elif status == "cancelled":
                self._transient = None  # cancelamento: volta direto ao repouso
            else:
                self._transient = (OrakState.WARNING, self.clock() + WARNING_HOLD_S, f"Tarefa terminou: {status}")
        elif t == "error":
            self._task, self._task_state = None, None
            self._transient = (OrakState.WARNING, self.clock() + WARNING_HOLD_S,
                               f"{ev.get('code', 'erro')}: {ev.get('message', '')}".strip())
        self._notify()
