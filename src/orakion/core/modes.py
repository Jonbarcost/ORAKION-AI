"""Modos cognitivos. Cada modo altera parâmetros reais de geração, contexto e orçamento."""

from __future__ import annotations

from dataclasses import dataclass

from orakion.errors import InvalidRequest, NotImplementedCapability

BASE_SYSTEM_PROMPT = (
    "Você é a ORAKION AI, um assistente local executado offline no computador do usuário. "
    "Responda em português brasileiro, salvo pedido em contrário. Seja preciso e direto. "
    "Diferencie fatos, hipóteses e estimativas. Quando não houver informação suficiente, diga isso claramente "
    "em vez de inventar. Você não tem acesso à internet nem a ferramentas nesta versão: nunca afirme ter "
    "pesquisado, executado ações ou acessado arquivos."
)


@dataclass(frozen=True)
class CognitiveMode:
    key: str
    label: str
    implemented: bool
    max_tokens: int = 512
    temperature: float = 0.6
    history_messages: int = 12
    context_char_budget: int = 9000
    timeout_s: float = 180.0
    extra_instruction: str = ""
    max_tokens_thinking: int = 4096  # orçamento total (raciocínio + resposta) quando o roteador ativa raciocínio
    thinking_timeout_s: float = 1200.0


MODES: dict[str, CognitiveMode] = {
    "instantaneo": CognitiveMode("instantaneo", "Instantâneo", True, max_tokens=256, temperature=0.3,
                                 history_messages=4, context_char_budget=3000, timeout_s=180,
                                 extra_instruction="Responda de forma breve, em poucas frases."),
    "equilibrado": CognitiveMode("equilibrado", "Equilibrado", True, max_tokens=768, temperature=0.6,
                                 history_messages=12, context_char_budget=9000, timeout_s=300,
                                 max_tokens_thinking=4096, thinking_timeout_s=1200),
    "profundo": CognitiveMode("profundo", "Profundo", True, max_tokens=2048, temperature=0.5,
                              history_messages=24, context_char_budget=12000, timeout_s=900,
                              max_tokens_thinking=8192, thinking_timeout_s=3600,
                              extra_instruction=(
                                  "Analise o problema em etapas: objetivo, premissas, análise, conclusão e "
                                  "limitações. Sinalize incertezas e o que precisaria ser verificado.")),
    # Dependem de agentes/ferramentas/Guardian de execução (F4). Não simular.
    "especialista": CognitiveMode("especialista", "Especialista", False),
    "operacional": CognitiveMode("operacional", "Operacional", False),
    "auditoria": CognitiveMode("auditoria", "Auditoria", False),
}


def get_mode(key: str) -> CognitiveMode:
    mode = MODES.get(key)
    if mode is None:
        raise InvalidRequest(f"Modo desconhecido: {key}. Disponíveis: {', '.join(MODES)}")
    if not mode.implemented:
        raise NotImplementedCapability(
            f"O modo '{mode.label}' está planejado (F4: agentes, ferramentas e Guardian) e não está disponível "
            "nesta versão."
        )
    return mode


def system_prompt(mode: CognitiveMode) -> str:
    return BASE_SYSTEM_PROMPT + (" " + mode.extra_instruction if mode.extra_instruction else "")
