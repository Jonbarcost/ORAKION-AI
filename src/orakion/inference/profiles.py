"""Perfis de família de modelos: amostragem recomendada pelo fornecedor e capacidade de raciocínio.

Valores de amostragem vêm dos cartões de modelo dos fornecedores (registrados aqui como configuração,
revisáveis pelo LAB). Não alteram autorização nem segurança.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sampling:
    temperature: float
    top_p: float
    top_k: int | None = None
    min_p: float | None = None
    presence_penalty: float | None = None


@dataclass(frozen=True)
class FamilyProfile:
    family: str
    supports_thinking: bool
    thinking_control: str  # "enable_thinking" | "reasoning_effort" | "none"
    sampling_thinking: Sampling
    sampling_direct: Sampling
    notes: list[str] = field(default_factory=list)
    supports_tools: bool = False  # template com chamada de ferramentas (llama-server --jinja)


PROFILES: dict[str, FamilyProfile] = {
    "qwen3": FamilyProfile("qwen3", True, "enable_thinking", Sampling(0.6, 0.95, 20, 0.0), Sampling(0.7, 0.8, 20, 0.0),
                           ["Cartão Qwen3: thinking T=0.6/top_p=0.95/top_k=20; direto T=0.7/top_p=0.8/top_k=20"], True),
    "qwen3.5": FamilyProfile("qwen3.5", True, "enable_thinking", Sampling(0.6, 0.95, 20, 0.0),
                             Sampling(0.7, 0.8, 20, 0.0), ["Assumido igual ao Qwen3 até verificação no cartão"], True),
    "gpt-oss": FamilyProfile("gpt-oss", True, "reasoning_effort", Sampling(1.0, 1.0), Sampling(1.0, 1.0),
                             ["Cartão gpt-oss: T=1.0, top_p=1.0; raciocínio sempre ativo, esforço low/medium/high"],
                             supports_tools=True),
    "qwen2.5": FamilyProfile("qwen2.5", False, "none", Sampling(0.7, 0.8, 20), Sampling(0.7, 0.8, 20),
                             supports_tools=True),
    "default": FamilyProfile("default", False, "none", Sampling(0.6, 0.95), Sampling(0.6, 0.95)),
}


def detect_family(architecture: str | None, name: str | None) -> str:
    a = (architecture or "").lower()
    n = (name or "").lower()
    if "gpt-oss" in a or "gpt-oss" in n or "gptoss" in a:
        return "gpt-oss"
    if a.startswith("qwen35") or "qwen3.5" in n:
        return "qwen3.5"
    if a.startswith("qwen3") or "qwen3" in n:
        return "qwen3"
    if a.startswith("qwen2") or "qwen2.5" in n:
        return "qwen2.5"
    return "default"


def generation_overrides(family: str, thinking: bool, effort: str = "medium") -> dict:
    """Campos de GenerationParams para a família e o estado de raciocínio desejado."""
    p = PROFILES.get(family, PROFILES["default"])
    s = p.sampling_thinking if (thinking and p.supports_thinking) else p.sampling_direct
    out: dict = {"temperature": s.temperature, "top_p": s.top_p, "top_k": s.top_k, "min_p": s.min_p,
                 "presence_penalty": s.presence_penalty}
    if p.thinking_control == "enable_thinking":
        out["thinking"] = bool(thinking)
    elif p.thinking_control == "reasoning_effort":
        out["reasoning_effort"] = effort if thinking else "low"
    return out
