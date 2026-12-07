"""Roteador de modelos (F1): modelo selecionado, com fallback por memória disponível.

Roteamento por tarefa/idioma/qualidade depende de benchmarks do LAB (planejado).
"""

from __future__ import annotations

from dataclasses import dataclass

import psutil

from orakion.errors import InsufficientResources
from orakion.hardware.profiles import SYSTEM_RESERVE_GIB, fits_in_memory
from orakion.model_manager.catalog import ModelCatalog
from orakion.model_manager.manifest import ModelManifest


@dataclass
class RouteDecision:
    model: ModelManifest
    fallback: bool
    notice: str | None


def available_gib(loaded_bytes: int = 0) -> float:
    """Memória utilizável: disponível + o que o modelo já carregado ocupa, menos reserva do sistema."""
    return psutil.virtual_memory().available / 1024**3 + loaded_bytes / 1024**3 - SYSTEM_RESERVE_GIB


def route(catalog: ModelCatalog, ctx_size: int, loaded_sha: str | None = None,
          avail_gib: float | None = None) -> RouteDecision:
    preferred = catalog.selected()
    loaded_bytes = 0
    if loaded_sha:
        for m in catalog.ready_models():
            if m.sha256 == loaded_sha:
                loaded_bytes = m.size_bytes
    avail = available_gib(loaded_bytes) if avail_gib is None else avail_gib
    ok, need = fits_in_memory(preferred.size_bytes, ctx_size, avail)
    if ok:
        return RouteDecision(preferred, False, None)
    for m in catalog.ready_models():  # ordenado do maior para o menor
        if m.id == preferred.id:
            continue
        ok2, _ = fits_in_memory(m.size_bytes, ctx_size, avail)
        if ok2:
            return RouteDecision(
                m, True,
                f"Memória insuficiente para '{preferred.name}' (~{need} GiB necessários, {avail:.1f} GiB livres). "
                f"Usando '{m.name}' — capacidade reduzida.",
            )
    raise InsufficientResources(
        f"Nenhum modelo cabe na memória disponível ({avail:.1f} GiB livres; '{preferred.name}' requer ~{need} GiB). "
        "Feche aplicações, reduza o contexto ou importe um modelo menor.",
        detail={"available_gib": round(avail, 2), "required_gib": need},
    )
