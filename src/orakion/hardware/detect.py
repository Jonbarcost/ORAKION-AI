"""Inventário de hardware. Registra explicitamente o que não pôde ser verificado."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import psutil

GIB = 1024**3
_INTERESTING_FLAGS = ("sse4_2", "avx", "avx2", "avx512f", "avx512_vnni", "avx_vnni", "fma", "f16c", "amx_tile",
                      "neon", "asimd", "sve")


@dataclass
class GPUInfo:
    vendor: str
    name: str
    vram_total_gib: float | None = None
    driver: str | None = None
    source: str = ""


@dataclass
class HardwareReport:
    os: str
    os_version: str
    arch: str
    python: str
    cpu_model: str
    cpu_physical_cores: int | None
    cpu_logical_cores: int | None
    cpu_flags: list[str]
    ram_total_gib: float
    ram_available_gib: float
    disk_free_gib: float | None
    disk_path: str
    gpus: list[GPUInfo] = field(default_factory=list)
    temperatures_c: dict[str, float] = field(default_factory=dict)
    acceleration: list[str] = field(default_factory=list)
    not_verified: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _cpu_model_and_flags() -> tuple[str, list[str], list[str]]:
    notes: list[str] = []
    model = platform.processor() or ""
    flags: list[str] = []
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        txt = cpuinfo.read_text(errors="ignore")
        for line in txt.splitlines():
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
            if line.startswith(("flags", "Features")):
                all_flags = set(line.split(":", 1)[1].split())
                flags = [f for f in _INTERESTING_FLAGS if f in all_flags]
                break
    elif sys.platform == "win32":
        notes.append("cpu_flags: leitura de instruções não implementada no Windows nesta versão")
    else:
        notes.append("cpu_flags: /proc/cpuinfo indisponível")
    return model or "desconhecido", flags, notes


def _nvidia_gpus() -> list[GPUInfo]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            vram = float(parts[1]) / 1024 if parts[1].replace(".", "").isdigit() else None
            gpus.append(GPUInfo("NVIDIA", parts[0], vram, parts[2], "nvidia-smi"))
    return gpus


_PCI_VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel", "0x1af4": "Virtio", "0x1234": "QEMU"}


def _drm_gpus() -> list[GPUInfo]:
    base = Path("/sys/class/drm")
    if not base.is_dir():
        return []
    gpus = []
    for card in sorted(base.glob("card[0-9]")):
        vendor_file = card / "device" / "vendor"
        if not vendor_file.is_file():
            continue
        vid = vendor_file.read_text().strip()
        vram = None
        vf = card / "device" / "mem_info_vram_total"
        if vf.is_file():
            try:
                vram = int(vf.read_text().strip()) / GIB
            except ValueError:
                vram = None
        gpus.append(GPUInfo(_PCI_VENDORS.get(vid, vid), card.name, vram, None, "sysfs"))
    return gpus


def detect(disk_path: Path | None = None) -> HardwareReport:
    model, flags, notes = _cpu_model_and_flags()
    vm = psutil.virtual_memory()
    disk_path = disk_path or Path.home()
    try:
        disk_free = shutil.disk_usage(disk_path).free / GIB
    except OSError:
        disk_free = None
        notes.append(f"disco: não foi possível ler espaço livre em {disk_path}")

    gpus = _nvidia_gpus()
    if not gpus:
        gpus = _drm_gpus()
    if not gpus:
        notes.append("gpu: nenhuma GPU detectada (nvidia-smi ausente e sem dispositivos DRM)")
    elif any(g.vram_total_gib is None for g in gpus):
        notes.append("vram: não verificável para ao menos uma GPU")

    temps: dict[str, float] = {}
    try:
        for name, entries in (psutil.sensors_temperatures() or {}).items():
            for e in entries:
                if e.current:
                    temps[f"{name}:{e.label or 'temp'}"] = float(e.current)
    except (AttributeError, OSError):
        pass
    if not temps:
        notes.append("temperatura: sensores não acessíveis neste ambiente")

    accel = ["cpu"]
    if any(g.vendor == "NVIDIA" for g in gpus):
        accel.append("cuda (requer build llama.cpp com GGML_CUDA)")
    if any(g.vendor in ("AMD", "Intel", "NVIDIA") for g in gpus):
        accel.append("vulkan (requer build com GGML_VULKAN; não testado)")

    return HardwareReport(
        os=platform.system(), os_version=platform.version()[:120] if sys.platform == "win32" else _os_release(),
        arch=platform.machine(), python=platform.python_version(), cpu_model=model,
        cpu_physical_cores=psutil.cpu_count(logical=False), cpu_logical_cores=psutil.cpu_count(logical=True),
        cpu_flags=flags, ram_total_gib=round(vm.total / GIB, 2), ram_available_gib=round(vm.available / GIB, 2),
        disk_free_gib=round(disk_free, 2) if disk_free is not None else None, disk_path=str(disk_path),
        gpus=gpus, temperatures_c=temps, acceleration=accel, not_verified=notes,
    )


def _os_release() -> str:
    p = Path("/etc/os-release")
    if p.is_file():
        for line in p.read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    return platform.release()


def default_threads() -> int:
    phys = psutil.cpu_count(logical=False) or os.cpu_count() or 2
    return max(1, phys)
