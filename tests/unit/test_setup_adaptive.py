"""Primeira execução, pacote de modelos, integridade da instalação e ajuste adaptativo ao hardware."""

import json

import pytest

from orakion.errors import ModelIntegrityError
from orakion.hardware.adaptive import adapt
from orakion.hardware.detect import GPUInfo, HardwareReport
from orakion.inference.planner import HardwareBudget, plan_launch, ram_reserve_gib
from orakion.setup.integrity import build_manifest, verify_install
from orakion.setup.modelpack import build_pack, install_pack, verify_pack
from orakion.util import sha256_file
from tests.conftest import make_gguf


def hw(ram_total=15.7, ram_avail=11.0, flags=("avx2", "fma"), gpus=(), storage="SSD", disk=200.0):
    return HardwareReport("Windows", "Windows 11 (build 26100)", "AMD64", "3.13", "CPU X", 6, 12, list(flags),
                          ram_total, ram_avail, disk, "C:/", list(gpus), storage_kind=storage)


def test_reserve_is_proportional_and_bounded():
    assert ram_reserve_gib(8) == 1.25 and ram_reserve_gib(15.7) == 1.26 and ram_reserve_gib(64) == 2.5


def test_moe_runs_in_mmap_mode_when_ram_is_short_but_dense_does_not():
    meta_moe = {"n_layers": 24, "n_head_kv": 8, "key_length": 64, "value_length": 64, "expert_count": 32,
                "sliding_window": 128}
    gptoss = 12_109_566_624
    full = plan_launch(gptoss, meta_moe, HardwareBudget(16.0, ram_total_gib=15.7), 8192)
    assert full.feasible and full.memory_mode == "resident"
    assert full.repack and "--no-repack" not in full.extra_args()
    # 11 GiB disponíveis = 16 GB com ~4 GiB de outros programas: com repack o motor foi encerrado pelo sistema
    # (medido); o plano precisa manter os pesos mapeados do arquivo
    tight = plan_launch(gptoss, meta_moe, HardwareBudget(11.0, ram_total_gib=15.7), 8192)
    assert tight.feasible and tight.memory_mode == "mmap-moe" and "--no-repack" in tight.notes[0]
    assert not tight.repack and "--no-repack" in tight.extra_args()
    # 8 GiB disponíveis (7 GiB ocupados): ainda viável sem repack (medido: 2,7 tok/s)
    assert plan_launch(gptoss, meta_moe, HardwareBudget(8.0, ram_total_gib=15.7), 8192).feasible
    dense = plan_launch(gptoss, {"n_layers": 40, "n_head_kv": 8, "key_length": 128},
                        HardwareBudget(11.0, ram_total_gib=15.7))
    assert not dense.feasible


def test_adaptive_plan_for_16gb_windows_without_gpu():
    p = adapt(hw())
    assert p.threads == 6 and p.ctx_size == 8192 and p.max_resident == 1 and p.level == "ok"
    p = adapt(hw(flags=("sse4_2",), storage="HDD"))
    assert p.level == "limitado" and any("AVX2" in w for w in p.warnings) and any("HDD" in w for w in p.warnings)
    p = adapt(hw(ram_total=7.5))
    assert p.level == "insuficiente"
    p = adapt(hw(gpus=[GPUInfo("NVIDIA", "RTX", 8.0)]))
    assert any("GPU dedicada" in w for w in p.warnings) and p.engine_backend == "cpu"
    assert adapt(hw(ram_total=32)).max_resident == 2


def _manifest(tmp_path, gguf, name="m.json", **extra):
    man = {"name": "teste", "file_name": gguf.name, "sha256": sha256_file(gguf), "size_bytes": gguf.stat().st_size,
           "license": "MIT", "source": "local", "roles": ["general"],
           "evaluation": {"runs": [{"label": "d", "split": "dev", "pass_rate": 0.9},
                                   {"label": "h", "split": "holdout", "pass_rate": 0.9}]},
           "governance": {"authorization": {"level": "experimental", "roles": ["general"]}}, **extra}
    p = tmp_path / name
    p.write_text(json.dumps(man))
    return p


def test_model_pack_build_verify_install(tmp_path, ctx_factory):
    src = tmp_path / "src"
    src.mkdir()
    g = make_gguf(src / "modelo.gguf", name="modelo", n=256)
    pack = tmp_path / "ORAKION-Modelos"
    idx = build_pack(pack, [_manifest(tmp_path, g)], src)
    assert idx["format"] == "orakion-model-pack/1" and (pack / "SHA256SUMS").is_file()
    assert all(r["ok"] for r in verify_pack(pack))
    ctx = ctx_factory(with_model=False)
    res = install_pack(ctx, pack, copy=False)
    assert res[0]["status"] == "experimental" and ctx.catalog.selected().name == "teste"
    # adulteração detectada
    data = bytearray((pack / "modelo.gguf").read_bytes())
    data[-1] ^= 0xFF
    (pack / "modelo.gguf").write_bytes(bytes(data))
    assert not verify_pack(pack)[0]["ok"]


def test_model_pack_refuses_mismatching_source(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    g = make_gguf(src / "modelo.gguf", name="modelo", n=64)
    man = _manifest(tmp_path, g)
    d = json.loads(man.read_text())
    d["sha256"] = "0" * 64
    man.write_text(json.dumps(d))
    with pytest.raises(ModelIntegrityError):
        build_pack(tmp_path / "out", [man], src)


def test_install_manifest_detects_tampering(tmp_path):
    app = tmp_path / "ORAKION"
    (app / "engine").mkdir(parents=True)
    (app / "OrakionAI.exe").write_bytes(b"gui")
    (app / "engine" / "llama-server.exe").write_bytes(b"motor")
    build_manifest(app, "0.3.0.dev0")
    assert verify_install(app) == []
    (app / "engine" / "llama-server.exe").write_bytes(b"motor adulterado")
    assert verify_install(app)[0]["file"] == "engine/llama-server.exe"


def test_windows_executables_have_distinct_names_ignoring_case():
    """No Windows, nomes que só diferem em maiúsculas são o MESMO arquivo: a CLI sobrescrevia a interface."""
    import re
    from pathlib import Path

    spec = (Path(__file__).resolve().parents[2] / "packaging" / "windows" / "orakion.spec").read_text(encoding="utf-8")
    names = re.findall(r'EXE\([^)]*?name="([^"]+)"', spec, re.S)
    assert len(names) == 2 and len({n.lower() for n in names}) == 2, names
