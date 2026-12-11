"""Embeddings locais para a busca semântica (llama.cpp em modo --embedding, somente loopback).

- O modelo de embedding é um GGUF do catálogo com papel "embedding" (ex.: Qwen3-Embedding-0.6B, Apache-2.0).
- O processo é iniciado sob demanda, com contexto pequeno, e encerrado após ociosidade: em máquinas de 16 GB não
  disputa memória com o modelo de conversa por mais tempo que o necessário (~0,7 GB enquanto ativo).
- Vetores são normalizados (cosseno = produto interno) e guardados como float32 no SQLite.
- Consultas recebem a instrução recomendada pelo fornecedor do modelo; documentos não.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

QUERY_INSTRUCTION = "Instruct: Dada uma pergunta, recupere trechos de documentos que a respondam\nQuery:"
IDLE_SHUTDOWN_S = 300.0
BATCH = 16
MAX_CHARS = 6000  # o contexto do servidor de embedding é 2048 tokens; trechos maiores são cortados


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


MIN_FREE_MARGIN = 768 * 2**20  # contexto, lotes e folga para o sistema


class EmbeddingService:
    """Gerencia um llama-server de embeddings sob demanda."""

    def __init__(self, binary: Path, model_path: Path, model_sha256: str, *, threads: int | None = None,
                 log_dir: Path | None = None, idle_s: float = IDLE_SHUTDOWN_S):
        self.binary = Path(binary)
        self.model_path = Path(model_path)
        self.model_sha256 = model_sha256
        self.threads = threads
        self.log_dir = log_dir
        self.idle_s = idle_s
        self._proc: subprocess.Popen | None = None
        self._port = 0
        self._lock = threading.RLock()
        self._last = 0.0
        self._timer: threading.Timer | None = None
        self.dim: int | None = None

    @property
    def model_id(self) -> str:
        return self.model_sha256

    def _start(self) -> None:
        import httpx
        import psutil

        # ORA-3: num PC de 16 GB com o modelo grande carregado, subir o servidor de busca pode esgotar a RAM e
        # derrubar o programa. Sem folga, falha com mensagem clara; o documento fica com busca só lexical.
        need = self.model_path.stat().st_size + MIN_FREE_MARGIN
        free = psutil.virtual_memory().available
        if free < need:
            raise MemoryError(f"memória insuficiente para o modelo de busca: {free / 2**30:.1f} GiB livres, "
                              f"precisa de {need / 2**30:.1f} GiB (feche o modelo grande ou use outra hora)")
        self._port = _free_port()
        args = [str(self.binary), "-m", str(self.model_path), "--embedding", "--pooling", "last", "-c", "2048",
                "-b", "2048", "-ub", "2048", "-np", "1", "--host", "127.0.0.1", "--port", str(self._port),
                "--no-webui", "--offline"]
        if self.threads:
            args += ["-t", str(self.threads)]
        log = open(self.log_dir / "embedding-server.log", "ab") if self.log_dir else subprocess.DEVNULL  # noqa: SIM115
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        self._proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise RuntimeError(f"o servidor de embedding encerrou ao iniciar (código {self._proc.returncode})")
            try:
                if httpx.get(f"http://127.0.0.1:{self._port}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        self.close()
        raise RuntimeError("o servidor de embedding não ficou pronto em 120 s")

    def _arm_idle(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(self.idle_s, self._idle_check)
        self._timer.daemon = True
        self._timer.start()

    def _idle_check(self) -> None:
        with self._lock:
            if time.monotonic() - self._last >= self.idle_s - 0.5:
                self.close()

    def embed(self, texts: list[str], *, query: bool = False) -> np.ndarray:
        import httpx

        if not texts:
            return np.zeros((0, self.dim or 0), dtype=np.float32)
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            out = []
            for i in range(0, len(texts), BATCH):
                batch = [(QUERY_INSTRUCTION + t if query else t)[:MAX_CHARS] for t in texts[i:i + BATCH]]
                r = httpx.post(f"http://127.0.0.1:{self._port}/v1/embeddings", json={"input": batch}, timeout=300)
                r.raise_for_status()
                out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
            self._last = time.monotonic()
            self._arm_idle()
        v = np.asarray(out, dtype=np.float32)
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
        self.dim = v.shape[1]
        return v

    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def close(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            if self._proc is not None:
                if self._proc.poll() is None:
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                self._proc = None
