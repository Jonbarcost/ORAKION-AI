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
    storage_kind: str | None = None
    ram_swap_gib: float | None = None

    @property
    def dedicated_gpus(self) -> list[GPUInfo]:
        """GPUs com VRAM própria utilizável (≥ 2 GiB) de fabricantes com backend no llama.cpp."""
        return [g for g in self.gpus if g.vendor in ("NVIDIA", "AMD", "Intel") and (g.vram_total_gib or 0) >= 2]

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
        model, flags = _win_cpu(model)
    else:
        notes.append("cpu_flags: /proc/cpuinfo indisponível")
    return model or "desconhecido", flags, notes


# IsProcessorFeaturePresent (winnt.h)
_WIN_PF = {"sse4_1": 37, "sse4_2": 38, "avx": 39, "avx2": 40, "avx512f": 41}


def _win_cpu(model: str) -> tuple[str, list[str]]:
    """Modelo do processador (registro) e instruções (IsProcessorFeaturePresent). Sem subprocessos."""
    import ctypes
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            model = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip() or model
    except OSError:
        pass
    k32 = ctypes.windll.kernel32
    flags = [name for name, pf in _WIN_PF.items() if k32.IsProcessorFeaturePresent(pf)]
    if "avx2" in flags:
        flags.append("fma")  # todo processador x86-64 com AVX2 comercializado também tem FMA3 (registrado como dedução)
    return model, flags


_WIN_DISPLAY_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _win_gpus() -> list[GPUInfo]:
    """GPUs pelo registro do Windows (classe de vídeo). VRAM por HardwareInformation.qwMemorySize, quando houver."""
    import winreg

    gpus: list[GPUInfo] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _WIN_DISPLAY_CLASS)
    except OSError:
        return gpus
    with root:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as k:
                    def val(name, _k=k):
                        try:
                            return winreg.QueryValueEx(_k, name)[0]
                        except OSError:
                            return None

                    desc = val("DriverDesc")
                    if not desc:
                        continue
                    vram = val("HardwareInformation.qwMemorySize")
                    if vram is None:
                        raw = val("HardwareInformation.MemorySize")
                        vram = int.from_bytes(raw[:4], "little") if isinstance(raw, bytes) else raw
                    vendor = str(val("ProviderName") or "")
                    for v in ("NVIDIA", "AMD", "Intel", "Microsoft"):
                        if v.lower() in (vendor + " " + str(desc)).lower():
                            vendor = v
                            break
                    gpus.append(GPUInfo(vendor or "desconhecido", str(desc),
                                        round(int(vram) / GIB, 2) if vram else None, val("DriverVersion"),
                                        "registro do Windows"))
            except OSError:
                continue
    return gpus


def _storage_kind(path: Path) -> str | None:
    """SSD/HDD do disco que contém o caminho (Linux: sysfs; Windows: PowerShell, se disponível)."""
    if sys.platform.startswith("linux"):
        try:
            dev = os.stat(path).st_dev
            major, minor = os.major(dev), os.minor(dev)
            link = Path(f"/sys/dev/block/{major}:{minor}").resolve()
            for cand in (link, link.parent):
                rot = cand / "queue" / "rotational"
                if rot.is_file():
                    return "HDD" if rot.read_text().strip() == "1" else "SSD"
        except (OSError, ValueError):
            return None
        return None
    if sys.platform == "win32":
        ps = shutil.which("powershell")
        if not ps:
            return None
        drive = str(path.resolve())[:1]
        cmd = (f"(Get-Partition -DriveLetter {drive} | Get-Disk | Get-PhysicalDisk).MediaType")
        try:
            out = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                                 text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            kind = out.stdout.strip()
            return kind if kind in ("SSD", "HDD", "SCM") else None
        except (subprocess.SubprocessError, OSError):
            return None
    return None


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


def detect(disk_path: Path | None = None, *, full: bool = True) -> HardwareReport:
    """full=False: pula as consultas lentas (tipo de disco, temperaturas) — uso no caminho de cada pedido."""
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
        gpus = _win_gpus() if sys.platform == "win32" else _drm_gpus()
    if not gpus:
        notes.append("gpu: nenhuma GPU detectada")
    elif any(g.vram_total_gib is None for g in gpus):
        notes.append("vram: não verificável para ao menos uma GPU")

    temps: dict[str, float] = {}
    try:
        if not full:
            raise AttributeError
        for name, entries in (psutil.sensors_temperatures() or {}).items():
            for e in entries:
                if e.current:
                    temps[f"{name}:{e.label or 'temp'}"] = float(e.current)
    except (AttributeError, OSError):
        pass
    if not temps and full:
        notes.append("temperatura: sensores não acessíveis neste ambiente")

    storage = _storage_kind(disk_path) if full else None
    if storage is None and full:
        notes.append("armazenamento: tipo (SSD/HDD) não verificado")
    accel = ["cpu"]
    if any(g.vendor == "NVIDIA" for g in gpus):
        accel.append("cuda (requer build llama.cpp com GGML_CUDA)")
    if any(g.vendor in ("AMD", "Intel", "NVIDIA") for g in gpus):
        accel.append("vulkan (requer build com GGML_VULKAN; não testado)")

    return HardwareReport(
        os=platform.system(), os_version=_win_version() if sys.platform == "win32" else _os_release(),
        arch=platform.machine(), python=platform.python_version(), cpu_model=model,
        cpu_physical_cores=psutil.cpu_count(logical=False), cpu_logical_cores=psutil.cpu_count(logical=True),
        cpu_flags=flags, ram_total_gib=round(vm.total / GIB, 2), ram_available_gib=round(vm.available / GIB, 2),
        disk_free_gib=round(disk_free, 2) if disk_free is not None else None, disk_path=str(disk_path),
        gpus=gpus, temperatures_c=temps, acceleration=accel, not_verified=notes, storage_kind=storage,
        ram_swap_gib=round(psutil.swap_memory().total / GIB, 2),
    )


def _win_version() -> str:
    v = sys.getwindowsversion()
    name = "Windows 11" if v.major == 10 and v.build >= 22000 else f"Windows {platform.release()}"
    return f"{name} (build {v.build})"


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
