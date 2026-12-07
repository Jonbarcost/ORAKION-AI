"""Ajuste adaptativo ao computador real: threads, contexto, modelos residentes e avisos.

Parte do inventário (`detect`) e produz parâmetros conservadores. Nada aqui presume que o desempenho medido na
estação de desenvolvimento (Xeon, Linux) se repete no computador do proprietário: a velocidade real é medida
pelo diagnóstico (`orakion diagnose --engine`) e registrada.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from orakion.hardware.detect import HardwareReport
from orakion.inference.planner import HardwareBudget, plan_launch, ram_reserve_gib

# Abaixo disto, só um modelo profissional fica carregado por vez (evita paginação e esgotamento de memória).
SINGLE_MODEL_BELOW_GIB = 24.0


@dataclass
class ModelFit:
    name: str
    feasible: bool
    device: str
    ctx_size: int
    memory_mode: str
    est_ram_gib: float
    notes: list[str] = field(default_factory=list)
    reason: str | None = None


@dataclass
class AdaptivePlan:
    threads: int
    ctx_size: int
    max_resident: int
    ram_reserve_gib: float
    engine_backend: str
    warnings: list[str] = field(default_factory=list)
    models: list[ModelFit] = field(default_factory=list)
    level: str = "ok"  # ok | limitado | insuficiente

    def to_dict(self) -> dict:
        return asdict(self)

    def config_overrides(self) -> dict:
        """Valores para a seção [engine] do config.toml (aplicados na primeira execução)."""
        return {"threads": self.threads, "ctx_size": self.ctx_size, "max_resident": self.max_resident}


def adapt(hw: HardwareReport, models: list | None = None) -> AdaptivePlan:
    warnings: list[str] = []
    phys = hw.cpu_physical_cores or hw.cpu_logical_cores or 2
    threads = max(1, min(phys, 16))
    total = hw.ram_total_gib
    ctx = 8192 if total >= 12 else 4096
    max_resident = 1 if total < SINGLE_MODEL_BELOW_GIB else 2
    level = "ok"
    flags = set(hw.cpu_flags)
    if "avx2" not in flags and hw.arch.lower() in ("x86_64", "amd64"):
        warnings.append("Processador sem AVX2: a geração será bem mais lenta.")
        level = "limitado"
    if total < 8:
        warnings.append(f"RAM total de {total} GiB: abaixo do mínimo (8 GiB) para os modelos profissionais.")
        level = "insuficiente"
    elif total < 15:
        warnings.append(f"RAM total de {total} GiB: apenas o perfil Lite (modelos pequenos) é viável.")
        level = "limitado"
    if hw.storage_kind == "HDD":
        warnings.append("Os modelos estão num disco rígido (HDD): o carregamento será lento. Prefira um SSD.")
    if hw.disk_free_gib is not None and hw.disk_free_gib < 20:
        warnings.append(f"Pouco espaço livre em disco ({hw.disk_free_gib} GiB).")
    dedicated = hw.dedicated_gpus
    backend = "cpu"
    if dedicated:
        warnings.append("GPU dedicada detectada, mas o motor instalado é o de CPU: a aceleração por GPU é uma "
                        "etapa futura (Vulkan/CUDA) e ainda não foi validada.")
    fits: list[ModelFit] = []
    budget = HardwareBudget(ram_available_gib=hw.ram_available_gib, ram_total_gib=total)
    for m in models or []:
        mm = sum(e["size_bytes"] for e in m.extra_files if e.get("kind") == "mmproj")
        p = plan_launch(m.size_bytes, m.architecture_meta or {}, budget, ctx, extra_weights_bytes=mm)
        fits.append(ModelFit(m.name, p.feasible, p.device, p.ctx_size, p.memory_mode, p.est_ram_gib, p.notes,
                             p.reason))
    if models and not any(f.feasible for f in fits):
        warnings.append("Nenhum modelo instalado cabe na memória disponível agora. Feche programas e tente de novo.")
        level = "insuficiente"
    return AdaptivePlan(threads, ctx, max_resident, ram_reserve_gib(total), backend, warnings, fits, level)
