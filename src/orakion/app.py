"""Composição da aplicação (injeção de dependências). O Core não importa integrações opcionais."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import psutil

from orakion import __version__
from orakion.config import Config, load_config
from orakion.core.orchestrator import ChatService
from orakion.core.sessions import SessionStore
from orakion.core.tasks import TaskStore
from orakion.errors import EngineUnavailable
from orakion.guardian import network
from orakion.guardian.audit import AuditLog
from orakion.hardware.adaptive import SINGLE_MODEL_BELOW_GIB
from orakion.hardware.detect import default_threads, detect
from orakion.hardware.profiles import SYSTEM_RESERVE_GIB
from orakion.inference.base import CancelToken, ChatEngine, ChatMessage, GenerationParams, StreamEvent
from orakion.inference.llamacpp import LlamaServerEngine
from orakion.inference.planner import HardwareBudget, ram_available_gib
from orakion.inference.pool import ModelPool
from orakion.knowledge.store import KnowledgeStore
from orakion.memory.store import MemoryStore
from orakion.model_manager.catalog import ModelCatalog
from orakion.storage.db import Database, open_database


class UnavailableEngine:
    """Motor ausente: falha de forma explícita e acionável (nunca simula respostas)."""

    name = "indisponível"

    def __init__(self, reason: str):
        self.reason = reason

    def version(self) -> str:
        return "n/d"

    def load(self, model_path: str, model_sha256: str, **kwargs) -> None:
        raise EngineUnavailable(self.reason)

    def loaded_model(self) -> str | None:
        return None

    def stream_chat(self, messages: list[ChatMessage], params: GenerationParams,
                    cancel: CancelToken) -> Iterator[StreamEvent]:
        raise EngineUnavailable(self.reason)

    def health(self) -> dict:
        return {"engine": self.name, "alive": False, "reason": self.reason}

    def unload(self) -> None:
        return None


class EngineFacade:
    """Visão agregada dos motores do pool (saúde, versão, residentes) para interfaces e diagnóstico."""

    def __init__(self, pool: ModelPool, probe: ChatEngine):
        self.pool = pool
        self.probe = probe
        self.name = probe.name

    def version(self) -> str:
        return self.probe.version()

    def loaded_model(self) -> str | None:
        res = self.pool.resident()
        return res[0]["sha256"] if res else None

    def health(self) -> dict:
        h = self.probe.health() if isinstance(self.probe, UnavailableEngine) else {
            "engine": self.name, "version": self.version(), "binary": str(getattr(self.probe, "binary", ""))}
        res = self.pool.resident()
        return {**h, "alive": bool(res) or h.get("alive", False), "resident": res,
                "ram_budget_gib": round(self.pool.ram_budget_gib, 2), "vram_budget_gib": self.pool.vram_budget_gib,
                "max_resident": self.pool.max_resident}

    def unload(self) -> None:
        self.pool.unload_all()


def hardware_budget(binary_has_gpu: bool) -> HardwareBudget:
    vram: list[float] = []
    if binary_has_gpu:
        hw = detect(full=False)
        vram = [round((g.vram_total_gib or 0) * 0.9, 2) for g in hw.gpus if g.vram_total_gib]
    return HardwareBudget(ram_available_gib=ram_available_gib(), vram_free_gib=vram,
                          gpu_backend="gpu" if vram else None,
                          ram_total_gib=psutil.virtual_memory().total / 1024**3)


def engine_has_gpu(binary) -> bool:
    try:
        out = subprocess.run([str(binary), "--list-devices"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    lines = out.split("Available devices:")[-1].strip().splitlines()
    return bool(lines) and "(none)" not in lines[0]


@dataclass
class AppContext:
    config: Config
    db: Database
    audit: AuditLog
    catalog: ModelCatalog
    sessions: SessionStore
    tasks: TaskStore
    engine: EngineFacade
    chat: ChatService
    recovered_tasks: list[str]
    pool: ModelPool | None = None
    memory: MemoryStore | None = None
    knowledge: KnowledgeStore | None = None
    actions: object | None = None
    closed: bool = False

    def close(self) -> None:
        """Encerra motor, embedding e banco. Idempotente: a janela e quem criou o contexto podem fechar ambos."""
        if self.closed:
            return
        self.closed = True
        try:
            self.engine.unload()
            emb = self.knowledge.embedder() if self.knowledge else None
            if emb is not None and hasattr(emb, "close"):
                emb.close()
        finally:
            self.audit.record(actor="system", action="system.stopped", detail={"version": __version__})
            self.db.close()


def build_engine(cfg: Config) -> ChatEngine:
    binary = cfg.resolve_llama_server()
    if binary is None:
        return UnavailableEngine(
            "Binário llama-server não encontrado. Instale o runtime em "
            f"{cfg.runtime_dir / 'llama.cpp'} (scripts/build_llama_cpp.sh) ou defina ORAKION_LLAMA_SERVER."
        )
    return LlamaServerEngine(binary, threads=cfg.engine.threads or default_threads(), ctx_size=cfg.engine.ctx_size,
                             start_timeout_s=cfg.engine.start_timeout_s, logs_dir=cfg.logs_dir,
                             load_stall_s=cfg.engine.load_stall_s, load_max_s=cfg.engine.load_max_s,
                             max_restarts=cfg.engine.max_restarts, restart_window_s=cfg.engine.restart_window_s)


def make_embedder_provider(cfg: Config, catalog: ModelCatalog, test_double: bool):
    """Serviço de embeddings sob demanda para o modelo com papel 'embedding' (um por SHA-256)."""
    cache: dict = {}

    def provider():
        if test_double and "ORAKION_TEST_EMBEDDER" not in os.environ:
            return cache.get("double")
        m = catalog.embedding_model()
        binary = cfg.resolve_llama_server()
        if m is None or binary is None or not m.file_path:
            return None
        if m.sha256 not in cache:
            from orakion.knowledge.embed import EmbeddingService

            cache[m.sha256] = EmbeddingService(binary, Path(m.file_path), m.sha256,
                                               threads=cfg.engine.threads or default_threads(),
                                               log_dir=cfg.logs_dir)
        return cache[m.sha256]

    provider.cache = cache  # testes injetam uma dupla em cache["double"]
    return provider


def create_app_context(home: Path | None = None, *, engine: ChatEngine | None = None,
                       install_guard: bool = True) -> AppContext:
    cfg = load_config(home)
    cfg.ensure_dirs()
    db = open_database(cfg.db_path, cfg.backups_dir)
    audit = AuditLog(db)
    if install_guard and not cfg.network.allow_external:
        network.install_offline_guard(
            lambda dest: audit.record(actor="guardian", action="network.egress", decision="deny", resource=dest,
                                      outcome="blocked"))
    tasks = TaskStore(db)
    recovered = tasks.recover_interrupted()
    catalog = ModelCatalog(db, cfg.models_dir, audit)
    sessions = SessionStore(db)
    if engine is not None:
        probe, factory, gpu = engine, (lambda: engine), False
    else:
        probe = build_engine(cfg)
        gpu = (not isinstance(probe, UnavailableEngine)) and engine_has_gpu(probe.binary)
        def factory():
            return build_engine(cfg)
    total_ram = psutil.virtual_memory().total / 1024**3
    vram_budget = sum(hardware_budget(gpu).vram_free_gib) if gpu else 0.0
    # RAM limitada (< 24 GiB): um único modelo profissional carregado por vez (evita paginação e travamentos)
    max_resident = min(cfg.engine.max_resident, 1 if total_ram < SINGLE_MODEL_BELOW_GIB else cfg.engine.max_resident)
    pool = ModelPool(factory, ram_budget_gib=max(1.0, total_ram - SYSTEM_RESERVE_GIB), vram_budget_gib=vram_budget,
                     max_resident=max_resident)
    eng = EngineFacade(pool, probe)
    memory = MemoryStore(db, audit)
    knowledge = KnowledgeStore(db, audit, embedder_provider=make_embedder_provider(cfg, catalog, engine is not None))
    from orakion.actions.service import ActionService

    actions = ActionService(cfg.home, audit)
    chat = ChatService(catalog=catalog, pool=pool, sessions=sessions, tasks=tasks, audit=audit,
                       ctx_size=cfg.engine.ctx_size, budget_provider=lambda: hardware_budget(gpu),
                       manual_routing=cfg.routing_mode == "manual", memory=memory, knowledge=knowledge,
                       actions=actions)
    audit.record(actor="system", action="system.started",
                 detail={"version": __version__, "recovered_tasks": len(recovered),
                         "egress_blocked": network.guard_active()})
    return AppContext(cfg, db, audit, catalog, sessions, tasks, eng, chat, recovered, pool, memory, knowledge,
                      actions)
