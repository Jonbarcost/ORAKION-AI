"""Manifesto de modelo e leitura de metadados GGUF (sem executar código do modelo)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from orakion.errors import ModelIntegrityError

GGUF_MAGIC = b"GGUF"


class ModelManifest(BaseModel):
    schema_version: int = 2
    id: str | None = None
    name: str
    format: str = "gguf"
    architecture: str | None = None
    parameters: str | None = None
    quantization: str | None = None
    context_length: int | None = None
    tokenizer: str | None = None
    chat_template: bool = False
    sha256: str
    size_bytes: int
    license: str = Field(description="Identificador SPDX ou 'unknown'")
    license_url: str | None = None
    source: str = Field(description="Origem verificável: URL, mídia ou 'local'")
    source_revision: str | None = None
    redistribution_allowed: bool | None = None
    signature_status: str = "unsigned: a fonte não publica assinatura; integridade verificada por SHA-256"
    capabilities: list[str] = Field(default_factory=lambda: ["chat", "streaming"])
    compatibility: dict = Field(default_factory=lambda: {"engine": "llama.cpp"})
    requirements: dict = Field(default_factory=dict)
    benchmarks: list[dict] = Field(default_factory=list)
    # ---- v2: arquitetura multimodelos (Professional)
    family: str | None = None
    tier: str | None = Field(default=None, description="lite | standard | professional | enterprise")
    roles: list[str] = Field(default_factory=lambda: ["general"],
                             description="general, reasoning, code, planning, document, vision, tools, fallback")
    architecture_meta: dict = Field(default_factory=dict, description="camadas, cabeças KV, especialistas (MoE)")
    extra_files: list[dict] = Field(default_factory=list, description="fragmentos GGUF e projetor visual (mmproj)")
    evaluation: dict = Field(default_factory=lambda: {"status": "not_evaluated"},
                             description="resumo do ORAKION LAB; aprovação só com avaliação real")
    governance: dict = Field(default_factory=dict, description=(
        "decisões do proprietário: authorization (autorização EXPERIMENTAL supervisionada, distinta de "
        "homologação), restrictions (lab_only, no_tools), reviews (revisões independentes)"))
    file_path: str | None = None
    managed: bool = True
    imported_at: str | None = None
    notes: list[str] = Field(default_factory=list)


def check_magic(path: Path) -> None:
    with open(path, "rb") as f:
        if f.read(4) != GGUF_MAGIC:
            raise ModelIntegrityError(f"Arquivo não é GGUF válido (assinatura ausente): {path.name}")


def _field_value(reader, key: str):
    f = reader.fields.get(key)
    if f is None:
        return None
    try:
        return f.contents()
    except Exception:  # noqa: BLE001 - versões antigas do gguf-py
        try:
            return bytes(f.parts[f.data[0]]).decode("utf-8")
        except Exception:  # noqa: BLE001
            return None


def read_gguf_metadata(path: Path) -> dict:
    """Lê metadados do cabeçalho GGUF. Rejeita arquivos truncados ou corrompidos."""
    import gguf

    check_magic(path)
    try:
        reader = gguf.GGUFReader(str(path), "r")
    except Exception as e:  # noqa: BLE001
        raise ModelIntegrityError(f"GGUF corrompido ou truncado: {e}") from e
    arch = _field_value(reader, "general.architecture")
    ftype = _field_value(reader, "general.file_type")
    quant = None
    if ftype is not None:
        try:
            quant = gguf.LlamaFileType(int(ftype)).name.removeprefix("MOSTLY_")
        except ValueError:
            quant = f"file_type={ftype}"
    n_params = None
    try:
        n_params = sum(int(t.n_elements) for t in reader.tensors)
    except Exception:  # noqa: BLE001
        pass
    size_label = _field_value(reader, "general.size_label")
    if not size_label and n_params:
        size_label = f"{n_params / 1e9:.2f}B" if n_params >= 1e8 else f"{n_params / 1e6:.1f}M"
    def a(key):
        return _field_value(reader, f"{arch}.{key}") if arch else None

    meta = {
        "type": _field_value(reader, "general.type"),
        "n_layers": a("block_count"),
        "n_embd": a("embedding_length"),
        "n_head": a("attention.head_count"),
        "n_head_kv": a("attention.head_count_kv"),
        "key_length": a("attention.key_length"),
        "value_length": a("attention.value_length"),
        "expert_count": a("expert_count"),
        "expert_used_count": a("expert_used_count"),
        "full_attention_interval": a("full_attention_interval"),
        "sliding_window": a("attention.sliding_window"),
        "has_vision_encoder": _field_value(reader, "clip.has_vision_encoder"),
        "name": _field_value(reader, "general.name"),
        "architecture": arch,
        "quantization": quant,
        "parameters": size_label,
        "n_params": n_params,
        "context_length": _field_value(reader, f"{arch}.context_length") if arch else None,
        "tokenizer": _field_value(reader, "tokenizer.ggml.model"),
        "chat_template": "tokenizer.chat_template" in reader.fields,
        "license": _field_value(reader, "general.license"),
    }
    return meta
