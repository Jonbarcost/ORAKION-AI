"""Contratos do motor de inferência (independentes de implementação)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class GenerationParams:
    max_tokens: int = 512
    temperature: float = 0.6
    top_p: float = 0.95
    seed: int | None = None
    stop: list[str] = field(default_factory=list)
    timeout_s: float = 180.0


@dataclass
class StreamEvent:
    kind: str  # "delta" | "done"
    text: str = ""
    usage: dict | None = None
    timings: dict | None = None
    finish_reason: str | None = None


class CancelToken:
    """Sinal de cancelamento cooperativo com callbacks (ex.: fechar o stream HTTP)."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._callbacks: list[Callable[[], None]] = []
        self._lock = threading.Lock()
        self.reason: str | None = None

    def cancel(self, reason: str = "user") -> None:
        with self._lock:
            if self._event.is_set():
                return
            self.reason = reason
            self._event.set()
            callbacks = list(self._callbacks)
        for cb in callbacks:
            try:
                cb()
            except Exception:  # noqa: BLE001 - cancelamento deve sempre prosseguir
                pass

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def on_cancel(self, cb: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            if not self._event.is_set():
                self._callbacks.append(cb)
                return lambda: self._remove(cb)
        cb()
        return lambda: None

    def _remove(self, cb) -> None:
        with self._lock:
            if cb in self._callbacks:
                self._callbacks.remove(cb)


@runtime_checkable
class ChatEngine(Protocol):
    name: str

    def version(self) -> str: ...

    def load(self, model_path: str, model_sha256: str) -> None: ...

    def loaded_model(self) -> str | None: ...

    def stream_chat(self, messages: list[ChatMessage], params: GenerationParams,
                    cancel: CancelToken) -> Iterator[StreamEvent]: ...

    def health(self) -> dict: ...

    def unload(self) -> None: ...
