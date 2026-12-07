from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from orakion.inference.base import StreamEvent  # noqa: E402


class ScriptedEngine:
    """DUPLA DE TESTE (não faz parte do produto): emite tokens roteirizados.

    Usada somente para testar Core/Gateway sem pesos. A prova operacional usa o motor real
    (tests/integration, marcador `engine`).
    """

    name = "test-double/scripted"

    def __init__(self, tokens=None, delay=0.0, fail_after=None, block_event=None, finish="stop", reasoning=None):
        self.tokens = tokens or ["Olá", ", ", "mundo", "."]
        self.delay = delay
        self.fail_after = fail_after
        self.block_event = block_event
        self.finish = finish
        self.reasoning = reasoning or []  # emitido só na 1ª chamada (simula raciocínio longo)
        self.loaded = None
        self.calls = []

    def version(self):
        return "scripted-1"

    def load(self, model_path, model_sha256, **kwargs):
        self.loaded = model_sha256

    def loaded_model(self):
        return self.loaded

    def stream_chat(self, messages, params, cancel):
        self.calls.append((messages, params))
        if len(self.calls) == 1:
            for r in self.reasoning:
                if cancel.cancelled:
                    return
                yield StreamEvent("reasoning", text=r)
        for i, t in enumerate(self.tokens[: params.max_tokens]):
            if self.block_event is not None:
                self.block_event.wait(timeout=5)
            if cancel.cancelled:
                return
            if self.fail_after is not None and i >= self.fail_after:
                from orakion.errors import EngineCrashed
                raise EngineCrashed("falha simulada do motor")
            if self.delay:
                time.sleep(self.delay)
                if cancel.cancelled:
                    return
            yield StreamEvent("delta", text=t)
        yield StreamEvent("done", usage={"completion_tokens": len(self.tokens), "prompt_tokens": 10},
                          timings={"predicted_per_second": 100.0}, finish_reason=self.finish)

    def health(self):
        return {"engine": self.name, "alive": True, "version": "scripted-1"}

    def unload(self):
        self.loaded = None


def make_gguf(path: Path, name: str = "tiny-test", n: int = 64) -> Path:
    """GGUF mínimo e válido (metadados + 1 tensor) para testar o gerenciador de modelos."""
    import gguf

    w = gguf.GGUFWriter(str(path), "llama")
    w.add_name(name)
    w.add_context_length(256)
    w.add_file_type(0)
    w.add_tensor("token_embd.weight", np.arange(n, dtype=np.float32).reshape(8, n // 8))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ORAKION_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ORAKION_LLAMA_SERVER", raising=False)
    # orçamento de RAM fixo: o roteamento não pode depender da memória livre da máquina que roda os testes
    monkeypatch.setenv("ORAKION_RAM_AVAILABLE_GIB", "32")
    return tmp_path / "home"


@pytest.fixture
def gguf_file(tmp_path):
    return make_gguf(tmp_path / "tiny.gguf")


@pytest.fixture
def ctx_factory(home, gguf_file):
    from orakion.app import create_app_context

    made = []

    def factory(engine=None, with_model=True):
        ctx = create_app_context(home, engine=engine or ScriptedEngine(), install_guard=False)
        if with_model and not ctx.catalog.list():
            ctx.catalog.import_file(gguf_file, license="MIT", source="local-test")
        made.append(ctx)
        return ctx

    yield factory
    for c in made:
        try:
            c.db.close()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def _reset_network_guard():
    yield
    from orakion.guardian import network

    network.uninstall_offline_guard()
