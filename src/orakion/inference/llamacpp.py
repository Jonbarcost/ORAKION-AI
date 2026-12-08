"""Adaptador llama.cpp: executa `llama-server` como processo isolado, somente em loopback.

- Porta efêmera em 127.0.0.1 e chave de API aleatória por execução (outros processos locais
  não usam o motor sem a chave).
- `--offline` e build sem libcurl: o motor não baixa nada.
- Supervisão: detecta queda do processo, reinicia sob demanda com limite (circuit breaker).
- Cancelamento: fechar a conexão de streaming aborta a geração no servidor.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import threading
import time
from collections import deque
from collections.abc import Iterator
from pathlib import Path

import httpx

from orakion.errors import EngineCrashed, EngineError, EngineUnavailable
from orakion.guardian.redact import redact_text
from orakion.inference.base import CancelToken, ChatMessage, GenerationParams, StreamEvent
from orakion.util import utc_now

_STRIP_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy",
              "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Códigos NTSTATUS comuns quando um executável não consegue nem iniciar no Windows.
_WIN_EXIT = {
    0xC0000135: "DLL não encontrada",
    0xC000007B: "DLL de arquitetura incompatível",
    0xC0000139: "função ausente numa DLL",
    0xC000001D: "instrução de CPU não suportada",
    0xC0000005: "violação de acesso",
}


def describe_exit_code(code: int) -> str:
    """Descreve o código de saída do motor; no Windows, traduz os NTSTATUS de falha ao iniciar."""
    u = code & 0xFFFFFFFF
    if u in _WIN_EXIT:
        return f"o motor encerrou com 0x{u:08X}: {_WIN_EXIT[u]}"
    return f"o motor encerrou com código {code}"


class LlamaServerEngine:
    name = "llama.cpp/llama-server"

    def __init__(self, binary: Path, *, threads: int, ctx_size: int = 4096, start_timeout_s: float = 120.0,
                 logs_dir: Path | None = None, max_restarts: int = 3, restart_window_s: float = 300.0):
        self.binary = Path(binary)
        self.threads = threads
        self.ctx_size = ctx_size
        self.start_timeout_s = start_timeout_s
        self.logs_dir = logs_dir
        self.max_restarts = max_restarts
        self.restart_window_s = restart_window_s
        self._proc: subprocess.Popen | None = None
        self._port: int | None = None
        self._key: str | None = None
        self._model_path: str | None = None
        self._model_sha: str | None = None
        self._log_path: Path | None = None
        self._starts: deque[float] = deque()
        self._lock = threading.RLock()
        self._version: str | None = None
        self.crash_count = 0

    # ------------------------------------------------------------------
    def version(self) -> str:
        if self._version is None:
            try:
                out = subprocess.run([str(self.binary), "--version"], capture_output=True, text=True, timeout=20)
                txt = (out.stdout + out.stderr).strip().splitlines()
                if out.returncode != 0:
                    self._version = f"indisponível ({describe_exit_code(out.returncode)})"
                else:
                    self._version = next((ln for ln in txt if ln.startswith("version")), txt[0] if txt else "?")
            except (OSError, subprocess.SubprocessError) as e:
                self._version = f"indisponível ({e})"
        return self._version

    def loaded_model(self) -> str | None:
        return self._model_sha if self._alive() else None

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _base(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key}"}

    def load(self, model_path: str, model_sha256: str, *, extra_args: list[str] | None = None,
             ctx_size: int | None = None) -> None:
        """Carrega o modelo. `extra_args` vem do planejador de recursos (GPU/híbrido, mmproj, KV cache)."""
        with self._lock:
            if self._alive() and self._model_sha == model_sha256:
                return
            if extra_args is not None:
                self._extra_args = list(extra_args)
            if ctx_size is not None:
                self.ctx_size = ctx_size
            if self._proc is not None and self._proc.poll() is not None:
                self.crash_count += 1  # processo morreu sem unload(): queda registrada
            self.unload()
            now = time.monotonic()
            while self._starts and now - self._starts[0] > self.restart_window_s:
                self._starts.popleft()
            if len(self._starts) >= self.max_restarts + 1:
                raise EngineUnavailable(
                    f"Motor reiniciado {len(self._starts)} vezes em {int(self.restart_window_s)}s; "
                    "circuit breaker aberto. Verifique o log do motor e o modelo (orakion doctor)."
                )
            self._starts.append(now)
            if not self.binary.is_file():
                raise EngineUnavailable(f"Binário do motor não encontrado: {self.binary}")
            self._port = _free_port()
            self._key = secrets.token_urlsafe(24)
            cmd = [str(self.binary), "-m", model_path, "--host", "127.0.0.1", "--port", str(self._port),
                   "-c", str(self.ctx_size), "-t", str(self.threads), "-np", "1", "--api-key", self._key,
                   "--no-webui", "--offline", "--jinja", "--reasoning-format", "deepseek"]
            cmd += getattr(self, "_extra_args", [])
            env = {k: v for k, v in os.environ.items() if k not in _STRIP_ENV and not k.startswith("LLAMA_ARG_")}
            log_f = subprocess.DEVNULL
            if self.logs_dir:
                self.logs_dir.mkdir(parents=True, exist_ok=True)
                self._log_path = self.logs_dir / f"engine-{model_sha256[:8]}-{utc_now().replace(':', '')}.log"
                log_f = open(self._log_path, "wb")  # noqa: SIM115 - mantido aberto pelo processo
            try:
                self._proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                              env=env, cwd=str(Path(model_path).parent))
            finally:
                if log_f is not subprocess.DEVNULL:
                    log_f.close()
            self._model_path, self._model_sha = model_path, model_sha256
            self._wait_ready()

    def _wait_ready(self) -> None:
        deadline = time.monotonic() + self.start_timeout_s
        with httpx.Client(timeout=2.0) as c:
            while time.monotonic() < deadline:
                if self._proc and self._proc.poll() is not None:
                    raise EngineUnavailable(
                        f"Motor encerrou durante a inicialização (código {self._proc.returncode}). "
                        f"Últimas linhas do log: {self.log_tail()}"
                    )
                try:
                    r = c.get(self._base() + "/health", headers=self._headers())
                    if r.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
        self.unload()
        raise EngineUnavailable(f"Motor não ficou pronto em {self.start_timeout_s:.0f}s")

    def log_tail(self, n: int = 8) -> str:
        if not self._log_path or not self._log_path.is_file():
            return ""
        lines = self._log_path.read_text(errors="ignore").splitlines()[-n:]
        return redact_text(" | ".join(lines))

    def health(self) -> dict:
        return {"engine": self.name, "binary": str(self.binary), "version": self.version(), "alive": self._alive(),
                "model_sha256": self._model_sha if self._alive() else None, "pid": self._proc.pid if self._alive()
                else None, "ctx_size": self.ctx_size, "threads": self.threads, "crash_count": self.crash_count,
                "recent_starts": len(self._starts), "log": str(self._log_path) if self._log_path else None}

    def unload(self) -> None:
        with self._lock:
            p = self._proc
            self._proc = None
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=5)

    def kill_for_test(self) -> None:
        """Simula queda do processo (testes de recuperação)."""
        if self._proc:
            self._proc.kill()
            self._proc.wait(timeout=5)

    # ------------------------------------------------------------------
    def stream_chat(self, messages: list[ChatMessage], params: GenerationParams,
                    cancel: CancelToken) -> Iterator[StreamEvent]:
        if not self._alive():
            if self._model_path and self._model_sha:
                self.load(self._model_path, self._model_sha)  # reinício supervisionado com limite
            else:
                raise EngineUnavailable("Nenhum modelo carregado no motor.")
        body = {"messages": [m.to_api() for m in messages], "stream": True,
                "max_tokens": params.max_tokens, "temperature": params.temperature, "top_p": params.top_p,
                "stream_options": {"include_usage": True}, "cache_prompt": True}
        if params.top_k is not None:
            body["top_k"] = params.top_k
        if params.min_p is not None:
            body["min_p"] = params.min_p
        if params.presence_penalty is not None:
            body["presence_penalty"] = params.presence_penalty
        if params.seed is not None:
            body["seed"] = params.seed
        if params.stop:
            body["stop"] = params.stop
        kwargs = dict(params.template_kwargs or {})
        if params.thinking is not None:
            kwargs["enable_thinking"] = params.thinking
        if params.reasoning_effort:
            kwargs["reasoning_effort"] = params.reasoning_effort
            body["reasoning_effort"] = params.reasoning_effort
        if kwargs:
            body["chat_template_kwargs"] = kwargs
        if params.tools:
            body["tools"] = params.tools
            body["tool_choice"] = params.tool_choice or "auto"
        tool_acc: dict[int, dict] = {}
        timeout = httpx.Timeout(connect=5.0, read=params.timeout_s, write=30.0, pool=5.0)
        usage = timings = finish = None
        client = httpx.Client(timeout=timeout)
        try:
            with client.stream("POST", self._base() + "/v1/chat/completions", json=body,
                               headers=self._headers()) as resp:
                remove_cb = cancel.on_cancel(resp.close)
                try:
                    if resp.status_code != 200:
                        resp.read()
                        raise EngineError(f"Motor respondeu HTTP {resp.status_code}: {resp.text[:300]}")
                    for line in resp.iter_lines():
                        if cancel.cancelled:
                            return
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        chunk = json.loads(payload)
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        if chunk.get("timings"):
                            timings = chunk["timings"]
                        for ch in chunk.get("choices") or []:
                            if ch.get("finish_reason"):
                                finish = ch["finish_reason"]
                            delta = ch.get("delta") or {}
                            if delta.get("reasoning_content"):
                                yield StreamEvent("reasoning", text=delta["reasoning_content"])
                            if delta.get("content"):
                                yield StreamEvent("delta", text=delta["content"])
                            for tc in delta.get("tool_calls") or []:
                                acc = tool_acc.setdefault(tc.get("index", 0), {"id": None, "name": "", "arguments": ""})
                                acc["id"] = tc.get("id") or acc["id"]
                                fn = tc.get("function") or {}
                                acc["name"] += fn.get("name") or ""
                                acc["arguments"] += fn.get("arguments") or ""
                finally:
                    remove_cb()
        except httpx.HTTPError as e:
            if cancel.cancelled:
                return
            if not self._alive():
                raise EngineCrashed(f"O processo do motor caiu durante a geração: {self.log_tail(4)}") from e
            raise EngineError(f"Falha de comunicação com o motor: {type(e).__name__}: {e}") from e
        except (httpx.StreamClosed, RuntimeError, ValueError) as e:
            if cancel.cancelled:
                return
            raise EngineError(f"Fluxo do motor interrompido: {e}") from e
        finally:
            client.close()
        if cancel.cancelled:
            return
        for idx in sorted(tool_acc):
            yield StreamEvent("tool_call", tool_call=tool_acc[idx])
        yield StreamEvent("done", usage=usage, timings=timings, finish_reason=finish)
