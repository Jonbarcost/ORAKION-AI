from orakion.hardware.detect import GPUInfo, HardwareReport, detect
from orakion.hardware.profiles import fits_in_memory, propose_profile


def _hw(ram, gpus=()):
    return HardwareReport("Linux", "x", "x86_64", "3", "cpu", 4, 8, [], ram, ram, 100.0, "/", list(gpus))


def test_detect_reports_basics():
    hw = detect()
    assert hw.ram_total_gib > 0 and hw.cpu_logical_cores and hw.arch
    assert isinstance(hw.not_verified, list)


def test_profiles():
    assert propose_profile(_hw(6)).name == "Abaixo do mínimo"
    assert propose_profile(_hw(12)).name == "Lite"
    assert propose_profile(_hw(15.5)).name == "Standard"  # 16 GB nominal
    assert propose_profile(_hw(64, [GPUInfo("NVIDIA", "x", 24)])).name == "Professional"
    assert propose_profile(_hw(256, [GPUInfo("NVIDIA", "x", 48)])).name == "Enterprise"
    assert propose_profile(_hw(64)).name == "Standard"  # sem GPU não é Professional


def test_fits_in_memory():
    ok, need = fits_in_memory(1 * 1024**3, 4096, 4.0)
    assert ok and need < 4
    assert not fits_in_memory(8 * 1024**3, 4096, 4.0)[0]
