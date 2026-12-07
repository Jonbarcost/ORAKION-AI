"""Composição da aplicação (injeção de dependências). O Core não importa integrações opcionais."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from orakion import __version__
from orakion.config import Config, load_config
from orakion.core.orchestrator import ChatService
from orakion.core.sessions import SessionStore
from orakion.core.tasks import TaskStore
from orakion.errors import EngineUnavailable
from orakion.guardian import network
from orakion.guardian.audit import AuditLog
from orakion.hardware.detect import default_threads
from orakion.inference.base import CancelToken, ChatEngine, ChatMessage, GenerationParams, StreamEvent
from orakion.inference.llamacpp import LlamaServerEngine
from orakion.model_manager.catalog import ModelCatalog
from orakion.storage.db import Database, open_database


class UnavailableEngine:
    """Motor ausente: falha de forma explícita e acionável (nunca simula respostas)."""

    name = "indisponível"

    def __init__(self, reason: str):
        self.reason = reason

    def version(self) -> str:
        return "n/d"

    def load(self, model_path: str, model_sha256: str) -> None:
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


@dataclass
class AppContext:
    config: Config
    db: Database
    audit: AuditLog
    catalog: ModelCatalog
    sessions: SessionStore
    tasks: TaskStore
    engine: ChatEngine
    chat: ChatService
    recovered_tasks: list[str]

    def close(self) -> None:
        try:
            self.engine.unload()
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
                             max_restarts=cfg.engine.max_restarts, restart_window_s=cfg.engine.restart_window_s)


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
    eng = engine or build_engine(cfg)
    chat = ChatService(catalog=catalog, engine=eng, sessions=sessions, tasks=tasks, audit=audit,
                       ctx_size=cfg.engine.ctx_size)
    audit.record(actor="system", action="system.started",
                 detail={"version": __version__, "recovered_tasks": len(recovered),
                         "egress_blocked": network.guard_active()})
    return AppContext(cfg, db, audit, catalog, sessions, tasks, eng, chat, recovered)
