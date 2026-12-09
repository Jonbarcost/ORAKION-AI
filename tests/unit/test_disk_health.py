"""Saúde do disco: análise com os sinais reais do SSD que falhou no teste em máquina física (2026-12-08)."""

from __future__ import annotations

from orakion.health.disk import analyze, normalize_smartctl, normalize_windows, to_markdown

# Kingston SUV500M8240G como o CrystalDiskInfo e o PowerShell mostraram (valores brutos em decimal).
KINGSTON_FALHANDO = {
    "disks": [{"id": "0", "name": "KINGSTON SUV500M8240G", "media": "SSD", "bus": "SATA", "health": "Healthy"}],
    "reliability": [{"id": "0", "read_unc": None, "write_unc": None, "wear": None, "temp": 33, "hours": 45877}],
    "smart": [{"instance": "SCSI\\Disk&Ven_KINGSTON&Prod_SUV500M8240G\\4&1&0&000000_0", "attrs": [
        {"id": 5, "cur": 99, "worst": 99, "raw": 9},
        {"id": 9, "cur": 100, "worst": 100, "raw": 45877},
        {"id": 174, "cur": 100, "worst": 100, "raw": 6402},
        {"id": 187, "cur": 100, "worst": 100, "raw": 792},
        {"id": 197, "cur": 100, "worst": 100, "raw": 0},
        {"id": 199, "cur": 100, "worst": 100, "raw": 0},
        {"id": 231, "cur": 50, "worst": 50, "raw": 50},
    ]}],
    "events": [
        {"provider": "disk", "id": 154, "count": 10, "last": "2026-12-08T22:30:00Z"},
        {"provider": "disk", "id": 153, "count": 2, "last": "2026-12-08T22:10:00Z"},
        {"provider": "Microsoft-Windows-Ntfs", "id": 55, "count": 14928, "last": "2026-12-09T00:11:00Z"},
        {"provider": "Microsoft-Windows-WHEA-Logger", "id": 18, "count": 1, "last": "2026-12-08T21:00:00Z"},
    ],
    "volumes": [{"letter": "C", "health": "Warning"}],
}


def test_failing_ssd_is_a_failure_even_when_the_system_says_healthy():
    rep = analyze(normalize_windows(KINGSTON_FALHANDO))
    assert rep["status"] == "fail"
    codes = {f["code"] for f in rep["findings"]}
    assert {"uncorrectable", "reallocated", "event_disk_154", "event_ntfs_55", "whea", "volume",
            "power_loss"} <= codes
    assert "crc" not in codes, "CRC 0 não pode virar suspeita de cabo"
    assert "troque o disco" in rep["verdict"]
    assert rep["findings"][0]["level"] == "critical"
    disk = rep["disks"][0]
    assert disk["life_left_pct"] == 50 and disk["power_on_hours"] == 45877
    md = "\n".join(to_markdown(rep))
    assert "792 erros não corrigíveis" in md and "[FALHA]" in md


def test_informational_events_are_ignored():
    """Achado da CI: o Windows grava Ntfs 98 também como informação ("volume saudável")."""
    data = normalize_windows({
        "disks": [{"id": "0", "name": "Msft Virtual Disk", "media": "Unspecified", "health": "Healthy"}],
        "reliability": [{"id": "0", "read_unc": 0, "write_unc": 0, "wear": 0}],
        "events": [{"provider": "Microsoft-Windows-Ntfs", "id": 98, "level": 4, "count": 9},
                   {"provider": "Microsoft-Windows-Ntfs", "id": 98, "level": 2, "count": 1}],
        "volumes": [{"letter": "C", "health": "Healthy"}]})
    rep = analyze(data)
    assert [f["code"] for f in rep["findings"]] == ["event_ntfs_98"]
    assert "1×" in rep["findings"][0]["message"]
    assert rep["disks"][0]["life_left_pct"] is None


def test_crc_errors_only_point_to_the_cable():
    data = {"disks": [{"name": "HD", "health": "Healthy", "smart": {199: {"cur": 200, "worst": 200, "raw": 37}},
                       "reliability": None, "nvme": None}], "events": [], "volumes": []}
    rep = analyze(data)
    assert rep["status"] == "warn"
    assert "cabo" in rep["verdict"]


def test_healthy_disk():
    data = {"disks": [{"name": "Samsung 980", "media": "SSD", "health": "Healthy", "smart": {},
                       "reliability": {"read_unc": 0, "write_unc": 0, "wear": 3, "temp": 41, "hours": 1200},
                       "nvme": None}], "events": [], "volumes": [{"letter": "C", "health": "Healthy"}]}
    rep = analyze(data)
    assert rep["status"] == "ok" and rep["findings"] == []
    assert rep["disks"][0]["life_left_pct"] == 97


def test_no_data_is_not_reported_as_healthy():
    rep = analyze({"disks": [], "events": [], "volumes": [], "notes": ["SMART indisponível"]})
    assert rep["status"] == "ok"
    assert "Não foi possível" in rep["verdict"]


def test_smartctl_nvme_and_ata():
    data = normalize_smartctl([
        {"model_name": "WD Blue SN570", "device": {"name": "/dev/nvme0", "protocol": "NVMe"},
         "smart_status": {"passed": True},
         "nvme_smart_health_information_log": {"critical_warning": 0, "media_errors": 4, "percentage_used": 92,
                                               "unsafe_shutdowns": 12, "temperature": 45, "power_on_hours": 900}},
        {"model_name": "WDC WD30EZRZ", "device": {"name": "/dev/sda", "protocol": "ATA"},
         "smart_status": {"passed": False}, "rotation_rate": 5400,
         "ata_smart_attributes": {"table": [{"id": 197, "value": 200, "worst": 200, "raw": {"value": 8}}]}},
    ])
    rep = analyze(data)
    by = {(f["disk"], f["code"]) for f in rep["findings"]}
    assert ("WD Blue SN570", "media_errors") in by and ("WD Blue SN570", "life") in by
    assert ("WDC WD30EZRZ", "health") in by and ("WDC WD30EZRZ", "pending") in by
    assert rep["status"] == "fail"


def test_diagnosis_includes_disk_health(ctx_factory, monkeypatch):
    import orakion.health.disk as disk
    from orakion.health.diagnose import run_diagnosis
    from orakion.health.diagnose import to_markdown as diag_md

    monkeypatch.setattr(disk, "collect", lambda: normalize_windows(KINGSTON_FALHANDO))
    rep = run_diagnosis(ctx_factory())
    assert rep["disk_health"]["status"] == "fail"
    assert rep["status"] == "fail"
    assert "## Saúde do disco" in diag_md(rep)
