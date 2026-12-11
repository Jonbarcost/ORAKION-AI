"""Pool de modelos: vários motores residentes sob orçamento de RAM/VRAM, carregamento dinâmico e
descarregamento LRU. Cada motor é um processo llama-server isolado; uma geração por motor por vez.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field

from orakion.errors import InsufficientResources
from orakion.inference.planner import LaunchPlan


@dataclass
class Resident:
    sha256: str
    engine: object
    plan: LaunchPlan
    last_used: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    in_use: int = 0


class ModelPool:
    def __init__(self, engine_factory: Callable[[], object], ram_budget_gib: float, vram_budget_gib: float = 0.0,
                 max_resident: int = 2):
        self.engine_factory = engine_factory
        self.ram_budget_gib = ram_budget_gib
        self.vram_budget_gib = vram_budget_gib
        self.max_resident = max_resident
        self._res: dict[str, Resident] = {}
        self._lock = threading.RLock()
        self.events: list[dict] = []  # carregamentos/descargas (observabilidade)
        self.last_failure: dict | None = None  # última carga que falhou (para a barra de status)

    def resident(self) -> list[dict]:
        with self._lock:
            return [{"sha256": r.sha256, "device": r.plan.device, "ram_gib": r.plan.est_ram_gib,
                     "vram_gib": r.plan.est_vram_gib, "in_use": r.in_use, "last_used": r.last_used}
                    for r in self._res.values()]

    def is_resident(self, sha: str) -> bool:
        with self._lock:
            r = self._res.get(sha)
            return bool(r and (r.engine.loaded_model() == sha))

    def engine_of(self, sha: str):
        """Motor residente de um modelo (diagnóstico/testes); None se não residente."""
        with self._lock:
            r = self._res.get(sha)
            return r.engine if r else None

    def _usage(self) -> tuple[float, float]:
        return (sum(r.plan.est_ram_gib for r in self._res.values()),
                sum(r.plan.est_vram_gib for r in self._res.values()))

    def _evict_for(self, plan: LaunchPlan) -> None:
        while True:
            ram, vram = self._usage()
            fits = (ram + plan.est_ram_gib <= self.ram_budget_gib and vram + plan.est_vram_gib <= self.vram_budget_gib
                    + 1e-9 and len(self._res) < self.max_resident)
            if fits:
                return
            idle = sorted((r for r in self._res.values() if r.in_use == 0), key=lambda r: r.last_used)
            if not idle:
                raise InsufficientResources(
                    "Memória ocupada por modelos em uso; aguarde ou cancele tarefas em andamento.",
                    detail={"ram_in_use_gib": round(ram, 2), "needed_gib": plan.est_ram_gib})
            victim = idle[0]
            victim.engine.unload()
            del self._res[victim.sha256]
            self.events.append({"at": time.time(), "event": "unloaded", "sha256": victim.sha256, "reason": "lru"})

    @contextmanager
    def acquire(self, sha: str, model_path: str, plan: LaunchPlan, mmproj: str | None = None):
        """Garante o modelo carregado e reserva o motor para uma geração (fila por modelo)."""
        with self._lock:
            r = self._res.get(sha)
            if r is None:
                if plan.est_ram_gib > self.ram_budget_gib or plan.est_vram_gib > self.vram_budget_gib + 1e-9:
                    raise InsufficientResources(f"Plano excede o orçamento do pool ({plan.est_ram_gib} GiB RAM).")
                self._evict_for(plan)
                r = Resident(sha, self.engine_factory(), plan, time.time())
                self._res[sha] = r
            r.in_use += 1
        try:
            with r.lock:
                if r.engine.loaded_model() != sha:
                    try:
                        r.engine.load(model_path, sha, extra_args=plan.extra_args(mmproj), ctx_size=plan.ctx_size)
                    except Exception as e:
                        # carga falhou: o modelo NÃO fica registrado como residente (a interface não pode dizer
                        # "em memória" de um motor que não subiu)
                        self.last_failure = {"at": time.time(), "sha256": sha, "error": getattr(e, "message", str(e))}
                        with self._lock:
                            if self._res.get(sha) is r and r.in_use <= 1:
                                self._res.pop(sha, None)
                        raise
                    self.last_failure = None
                    self.events.append({"at": time.time(), "event": "loaded", "sha256": sha, "device": plan.device})
                yield r.engine
        finally:
            with self._lock:
                r.in_use -= 1
                r.last_used = time.time()

    def load_state(self, sha: str) -> dict:
        """Estado da carga do motor reservado para `sha` (idle se não houver ou o motor não informar)."""
        with self._lock:
            r = self._res.get(sha)
        fn = getattr(r.engine, "load_state", None) if r else None
        return fn() if fn else {"phase": "idle"}

    def abort_load(self, sha: str) -> None:
        with self._lock:
            r = self._res.get(sha)
        fn = getattr(r.engine, "abort_load", None) if r else None
        if fn:
            fn()

    def loading(self) -> dict | None:
        """Primeira carga em andamento, para a barra de status: {sha256, fraction, elapsed_s} ou None."""
        with self._lock:
            items = list(self._res.items())
        for sha, r in items:
            fn = getattr(r.engine, "load_state", None)
            st = fn() if fn else {}
            if st.get("phase") == "loading":
                return {"sha256": sha, **st}
        return None

    def unload_all(self) -> None:
        with self._lock:
            for r in self._res.values():
                r.engine.unload()
            self._res.clear()
