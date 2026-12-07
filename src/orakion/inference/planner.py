"""Planejador de recursos: decide CPU, GPU integral ou híbrido (camadas / especialistas MoE na CPU),
tamanho de contexto e tipo de KV cache, a partir dos metadados GGUF e do hardware detectado.

Estimativas conservadoras; o llama.cpp ainda aplica `--fit` para ajuste fino. Validação em GPU real
permanece PENDENTE (estação de desenvolvimento sem GPU) — ver docs/reports.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import psutil

GIB = 1024**3
KV_BYTES = {"f16": 2.0, "q8_0": 1.0625, "q4_0": 0.5625}
RAM_RESERVE_GIB = 2.5  # reserva máxima para o sistema operacional e a aplicação
RAM_RESERVE_MIN_GIB = 1.25
# calibrado (M-0003): gpt-oss-20b sem repack, com 7 GiB ocupados, manteve 5,87 de 11,28 GiB residentes
MOE_RESIDENT_EXPERT_SHARE = 0.47


def ram_reserve_gib(total_gib: float | None = None) -> float:
    """Reserva proporcional à RAM total (8%), entre 1,25 e 2,5 GiB. 'Disponível' já exclui o que o sistema usa;
    a reserva protege contra crescimento do próprio sistema e da aplicação durante a geração."""
    if total_gib is None:
        total_gib = psutil.virtual_memory().total / GIB
    return round(min(RAM_RESERVE_GIB, max(RAM_RESERVE_MIN_GIB, total_gib * 0.08)), 2)
VRAM_MARGIN_GIB = 1.0
COMPUTE_OVERHEAD_GIB = 0.6


@dataclass
class HardwareBudget:
    ram_available_gib: float
    vram_free_gib: list[float] = field(default_factory=list)  # por GPU
    gpu_backend: str | None = None  # "cuda" | "vulkan" | "metal" | None (motor compilado para CPU)
    ram_total_gib: float | None = None  # para a reserva proporcional (None: lê do sistema)


@dataclass
class LaunchPlan:
    feasible: bool
    device: str  # cpu | gpu | hybrid
    ctx_size: int
    kv_cache_type: str
    n_gpu_layers: int = 0
    n_cpu_moe: int = 0
    est_ram_gib: float = 0.0
    est_vram_gib: float = 0.0
    weights_gib: float = 0.0
    kv_gib: float = 0.0
    notes: list[str] = field(default_factory=list)
    reason: str | None = None
    memory_mode: str = "resident"  # resident | mmap-moe (especialistas MoE paginados sob demanda)

    @property
    def repack(self) -> bool:
        """Reempacotamento de pesos do llama.cpp para CPU: mais rápido, porém copia os pesos para memória anônima
        (não liberável pelo sistema). Medido (M-0003): gpt-oss-20b com repack = ~11 GiB anônimos e o motor é
        encerrado pelo sistema com 4 GiB ocupados por outros programas; sem repack os pesos ficam mapeados do
        arquivo (0,24 GiB anônimos) e a geração segue mais lenta (4,8 tok/s; 2,7 tok/s com 7 GiB ocupados)."""
        return self.memory_mode == "resident"

    def extra_args(self, mmproj: str | None = None) -> list[str]:
        args = ["-ngl", str(self.n_gpu_layers)]
        if not self.repack:
            args += ["--no-repack"]
        if self.n_cpu_moe:
            args += ["--n-cpu-moe", str(self.n_cpu_moe)]
        if self.kv_cache_type != "f16":
            args += ["-ctk", self.kv_cache_type, "-ctv", self.kv_cache_type, "-fa", "on"]
        if mmproj:
            args += ["--mmproj", mmproj]
            if self.device == "cpu":
                args += ["--no-mmproj-offload"]
        return args


def kv_cache_gib(meta: dict, ctx: int, kv_type: str = "f16") -> float:
    layers = meta.get("n_layers") or 32
    interval = meta.get("full_attention_interval")
    attn_layers = layers / interval if interval else layers  # híbridos SSM: só camadas de atenção têm KV
    kv_heads = meta.get("n_head_kv") or meta.get("n_head") or 8
    k = meta.get("key_length") or ((meta.get("n_embd") or 4096) // (meta.get("n_head") or 32))
    v = meta.get("value_length") or k
    return attn_layers * kv_heads * (k + v) * ctx * KV_BYTES[kv_type] / GIB


def plan_launch(weights_bytes: int, meta: dict, budget: HardwareBudget, ctx_size: int = 8192,
                min_ctx: int = 4096, extra_weights_bytes: int = 0) -> LaunchPlan:
    """Escolhe a configuração de maior qualidade que cabe: prefere contexto pedido com KV f16, depois KV q8_0,
    depois contexto menor (até min_ctx). Nunca reduz a quantização dos pesos (decisão do catálogo/LAB)."""
    weights = (weights_bytes + extra_weights_bytes) / GIB
    layers = meta.get("n_layers") or 32
    is_moe = bool(meta.get("expert_count"))
    ram = budget.ram_available_gib - ram_reserve_gib(budget.ram_total_gib)
    vram = max(budget.vram_free_gib) - VRAM_MARGIN_GIB if (budget.vram_free_gib and budget.gpu_backend) else 0.0
    attempts = []
    c = ctx_size
    while c >= min_ctx:
        attempts += [(c, "f16"), (c, "q8_0")]
        c //= 2
    last = None
    for ctx, kvt in attempts:
        kv = kv_cache_gib(meta, ctx, kvt)
        notes = []
        if ctx < ctx_size:
            notes.append(f"contexto reduzido de {ctx_size} para {ctx} por memória")
        if kvt != "f16":
            notes.append("KV cache quantizado (q8_0) para caber")
        # 1) GPU integral
        if vram > 0 and weights + kv + COMPUTE_OVERHEAD_GIB <= vram and ram >= 1.0:
            return LaunchPlan(True, "gpu", ctx, kvt, n_gpu_layers=999, est_ram_gib=1.0,
                              est_vram_gib=round(weights + kv + COMPUTE_OVERHEAD_GIB, 2), weights_gib=round(weights, 2),
                              kv_gib=round(kv, 2), notes=notes)
        # 2) híbrido
        if vram > COMPUTE_OVERHEAD_GIB + kv:
            gpu_room = vram - COMPUTE_OVERHEAD_GIB - kv
            per_layer = weights / layers
            if is_moe:
                # atenção + KV na GPU; especialistas das primeiras N camadas ficam na CPU
                expert_share = 0.9
                dense_part = weights * (1 - expert_share)
                if dense_part <= gpu_room:
                    experts_on_gpu_layers = int((gpu_room - dense_part) // (per_layer * expert_share))
                    n_cpu_moe = max(0, layers - experts_on_gpu_layers)
                    cpu_w = n_cpu_moe * per_layer * expert_share
                    if cpu_w + 0.5 <= ram:
                        return LaunchPlan(True, "hybrid", ctx, kvt, n_gpu_layers=999, n_cpu_moe=n_cpu_moe,
                                          est_ram_gib=round(cpu_w + 0.5, 2), est_vram_gib=round(vram, 2),
                                          weights_gib=round(weights, 2), kv_gib=round(kv, 2),
                                          notes=notes + [f"MoE: especialistas de {n_cpu_moe}/{layers} camadas na CPU"])
            else:
                ngl = int(gpu_room // per_layer)
                cpu_w = (layers - ngl) * per_layer
                if ngl > 0 and cpu_w + 0.5 <= ram:
                    return LaunchPlan(True, "hybrid", ctx, kvt, n_gpu_layers=ngl, est_ram_gib=round(cpu_w + 0.5, 2),
                                      est_vram_gib=round(ngl * per_layer + kv + COMPUTE_OVERHEAD_GIB, 2),
                                      weights_gib=round(weights, 2), kv_gib=round(kv, 2),
                                      notes=notes + [f"{ngl}/{layers} camadas na GPU"])
        # 3) CPU
        need = weights + kv + COMPUTE_OVERHEAD_GIB
        if need <= ram:
            return LaunchPlan(True, "cpu", ctx, kvt, est_ram_gib=round(need, 2), weights_gib=round(weights, 2),
                              kv_gib=round(kv, 2), notes=notes)
        last = need
    # 4) MoE em RAM limitada: os pesos são mapeados (mmap) e os especialistas pouco usados podem ser paginados
    #    pelo sistema. Funciona com menos RAM, porém mais lento; a velocidade real é medida pelo diagnóstico.
    if is_moe:
        for ctx, kvt in attempts:
            kv = kv_cache_gib(meta, ctx, kvt)
            need_low = weights * 0.1 + weights * 0.9 * MOE_RESIDENT_EXPERT_SHARE + kv + COMPUTE_OVERHEAD_GIB
            if need_low <= ram:
                notes = ["memória ajustada: pesos mapeados do arquivo, sem reempacotar (--no-repack); cerca de 40% "
                         "mais lento, mas o sistema pode liberar memória para outros programas sem encerrar o motor"]
                if ctx < ctx_size:
                    notes.append(f"contexto reduzido de {ctx_size} para {ctx} por memória")
                return LaunchPlan(True, "cpu", ctx, kvt, est_ram_gib=round(need_low, 2), weights_gib=round(weights, 2),
                                  kv_gib=round(kv, 2), notes=notes, memory_mode="mmap-moe")
    return LaunchPlan(False, "none", min_ctx, "q8_0", weights_gib=round(weights, 2),
                      reason=f"Não cabe: requer ~{last:.1f} GiB de RAM (disponível {ram:.1f} GiB após reserva) e "
                             f"VRAM livre {max(vram, 0):.1f} GiB. Use GPU, mais RAM ou um modelo menor.")


def ram_available_gib() -> float:
    """RAM disponível agora. ORAKION_RAM_AVAILABLE_GIB fixa o valor (testes herméticos e simulação de perfis
    de hardware: permite verificar o roteamento de uma máquina menor sem trocá-la)."""
    env = os.environ.get("ORAKION_RAM_AVAILABLE_GIB")
    if env:
        return float(env)
    return psutil.virtual_memory().available / 1024**3
