"""Configuração e layout de diretórios.

Bancos, modelos e logs ficam FORA do diretório de código, em ORAKION_HOME:
  Linux:   $XDG_DATA_HOME/orakion-ai  (padrão ~/.local/share/orakion-ai)
  Windows: %LOCALAPPDATA%\\OrakionAI
"""

from __future__ import annotations

import os
import shutil
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


def default_home() -> Path:
    env = os.environ.get("ORAKION_HOME")
    if env:
        return Path(env).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "OrakionAI"
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "orakion-ai"


@dataclass
class EngineConfig:
    llama_server_path: str | None = None
    threads: int = 0  # 0 = automático (núcleos físicos)
    ctx_size: int = 8192
    max_resident: int = 2  # modelos simultaneamente carregados (limitado também pelo orçamento de memória)
    start_timeout_s: float = 120.0  # espera mínima; depois disso só falha se a carga parar de progredir
    load_stall_s: float = 120.0  # carga sem nenhum progresso por este tempo = travada
    load_max_s: float = 3600.0  # teto absoluto (HD muito lento ainda carrega; processo travado não espera para sempre)
    max_restarts: int = 3
    restart_window_s: float = 300.0


@dataclass
class NetworkConfig:
    # Padrão: nenhuma comunicação externa. Somente loopback.
    allow_external: bool = False


@dataclass
class GatewayConfig:
    host: str = "127.0.0.1"
    port: int = 8765


@dataclass
class Config:
    home: Path
    engine: EngineConfig = field(default_factory=EngineConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    gateway: GatewayConfig = field(default_factory=GatewayConfig)
    default_mode: str = "equilibrado"
    routing_mode: str = "auto"  # auto (classificador + LAB) | manual (modelo selecionado tem prioridade)

    @property
    def db_path(self) -> Path:
        return self.home / "data" / "orakion.sqlite3"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.home / "backups"

    @property
    def runtime_dir(self) -> Path:
        return self.home / "runtime"

    @property
    def secrets_dir(self) -> Path:
        return self.home / "secrets"

    def ensure_dirs(self) -> None:
        for d in (self.home, self.db_path.parent, self.models_dir, self.logs_dir, self.backups_dir,
                  self.runtime_dir, self.secrets_dir):
            d.mkdir(parents=True, exist_ok=True)
        from orakion.util import restrict_to_owner

        restrict_to_owner(self.secrets_dir)

    def resolve_llama_server(self) -> Path | None:
        """Localiza o binário llama-server (nunca baixa nada)."""
        candidates: list[Path] = []
        if os.environ.get("ORAKION_LLAMA_SERVER"):
            candidates.append(Path(os.environ["ORAKION_LLAMA_SERVER"]))
        if self.engine.llama_server_path:
            candidates.append(Path(self.engine.llama_server_path))
        exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        bundled = bundled_engine_dir()
        if bundled:
            candidates.append(bundled / exe)  # motor empacotado com o instalador
        candidates.append(self.runtime_dir / "llama.cpp" / exe)
        found = shutil.which(exe)
        if found:
            candidates.append(Path(found))
        for c in candidates:
            if c.is_file() and os.access(c, os.X_OK):
                return c.resolve()
        return None


def app_dir() -> Path | None:
    """Diretório da aplicação instalada (executável congelado pelo PyInstaller), ou None em desenvolvimento."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    env = os.environ.get("ORAKION_APP_DIR")
    return Path(env).resolve() if env else None


def bundled_engine_dir() -> Path | None:
    d = app_dir()
    return d / "engine" if d and (d / "engine").is_dir() else None


def load_config(home: Path | None = None) -> Config:
    home = home or default_home()
    cfg = Config(home=home)
    path = home / "config.toml"
    if path.is_file():
        with open(path, "rb") as f:
            data = tomllib.load(f)
        for section, obj in (("engine", cfg.engine), ("network", cfg.network), ("gateway", cfg.gateway)):
            for k, v in (data.get(section) or {}).items():
                if hasattr(obj, k):
                    setattr(obj, k, v)
        if "routing_mode" in data:
            cfg.routing_mode = str(data["routing_mode"])
        if "default_mode" in data:
            cfg.default_mode = str(data["default_mode"])
    return cfg
