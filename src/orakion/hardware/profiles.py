"""Perfis de hardware (referências iniciais da especificação, NÃO garantias).

Lite: 8–16 GB RAM, modelos 1–4B | Standard: 16–32 GB, 7–8B quantizados |
Professional: 64 GB + GPU 16–24 GB | Enterprise: 128 GB+.
Memória nominal "16 GB" costuma reportar ~15,5 GiB; aplicamos tolerância de 6%.
"""

from __future__ import annotations

from dataclasses import dataclass

from orakion.hardware.detect import HardwareReport

TOLERANCE = 0.94
SYSTEM_RESERVE_GIB = 2.5  # SO + aplicação + embeddings futuros


@dataclass
class Profile:
    name: str
    rationale: str
    recommended_params_b: str
    max_model_file_gib: float


def propose_profile(hw: HardwareReport) -> Profile:
    ram = hw.ram_total_gib / TOLERANCE
    max_vram = max((g.vram_total_gib or 0.0) for g in hw.gpus) if hw.gpus else 0.0
    budget = max(0.0, hw.ram_total_gib - SYSTEM_RESERVE_GIB)
    if ram >= 128 and max_vram >= 24:
        return Profile("Enterprise", f"RAM {hw.ram_total_gib} GiB e VRAM {max_vram:.0f} GiB",
                       "dimensionar por benchmark", budget)
    if ram >= 64 and max_vram >= 16:
        return Profile("Professional", f"RAM {hw.ram_total_gib} GiB e VRAM {max_vram:.0f} GiB",
                       "14B+ conforme contexto", budget)
    if ram >= 16:
        return Profile("Standard", f"RAM {hw.ram_total_gib} GiB" + ("" if max_vram else ", sem GPU dedicada"),
                       "7–8B quantizado (Q4)", budget)
    if ram >= 8:
        return Profile("Lite", f"RAM {hw.ram_total_gib} GiB", "1–4B quantizado", budget)
    return Profile("Abaixo do mínimo", f"RAM {hw.ram_total_gib} GiB < 8 GB", "≤1B (experimental)", budget)


def fits_in_memory(model_size_bytes: int, ctx_size: int, available_gib: float) -> tuple[bool, float]:
    """Estimativa conservadora: arquivo + KV cache aproximado + overhead de 0,5 GiB."""
    need = model_size_bytes / 1024**3 * 1.1 + ctx_size * 0.00012 + 0.5
    return need <= available_gib, round(need, 2)
