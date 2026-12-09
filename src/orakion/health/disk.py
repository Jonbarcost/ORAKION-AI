"""Saúde do disco: SMART, contadores de confiabilidade e eventos do sistema, com um veredito em português.

Nasceu do teste em máquina física com um SSD que perdia gravações: os sinais estavam todos disponíveis no
próprio sistema (atributos SMART, eventos `disk` e `Ntfs`, WHEA), mas ninguém os juntava. Este módulo junta.

- `collect()` lê o que o sistema oferece, sem instalar nada e sem rede. No Windows usa o PowerShell
  (Get-PhysicalDisk, Get-StorageReliabilityCounter, a tabela SMART do WMI quando há permissão e os eventos dos
  últimos 30 dias); no Linux usa o `smartctl -j`, se existir. Nunca lança exceção: o que não der para ler vira
  uma nota.
- `analyze()` é uma função pura: recebe o que foi coletado e devolve achados, estado (ok/warn/fail) e veredito.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

# Atributos SMART ATA (ids decimais) com interpretação estável entre fabricantes.
REALLOCATED = 5
POWER_ON_HOURS = 9
POWER_CYCLES = 12
UNEXPECTED_POWER_LOSS = (174, 192)
REPORTED_UNCORRECTABLE = 187
TEMPERATURE = (194, 190)
PENDING = 197
OFFLINE_UNCORRECTABLE = 198
UDMA_CRC = 199
SSD_LIFE_LEFT = 231

# (provedor, id do evento) → (nível, explicação). Provedores normalizados em minúsculas e sem prefixo.
EVENTS = {
    ("disk", 7): ("critical", "bloco defeituoso no disco"),
    ("disk", 51): ("warn", "erro de paginação no disco"),
    ("disk", 153): ("warn", "operação de disco repetida"),
    ("disk", 154): ("critical", "operação de disco falhou por erro de hardware"),
    ("ntfs", 55): ("critical", "estrutura do sistema de arquivos corrompida"),
    ("ntfs", 98): ("critical", "o volume precisa de reparo"),
    ("ntfs", 140): ("warn", "falha ao gravar o log de transações do NTFS"),
}
WHEA_FATAL = {1, 18, 20}

_ORDER = {"ok": 0, "info": 0, "warn": 1, "critical": 2}

_PS = r"""
$ErrorActionPreference='SilentlyContinue'
$o=[ordered]@{}
$o.disks=@(Get-PhysicalDisk | ForEach-Object {[ordered]@{id=[string]$_.DeviceId;name=$_.FriendlyName;media=[string]$_.MediaType;bus=[string]$_.BusType;health=[string]$_.HealthStatus;status=($_.OperationalStatus -join ',');size=$_.Size}})
$o.reliability=@(Get-PhysicalDisk | ForEach-Object { $d=$_; $r=$d | Get-StorageReliabilityCounter; if($r){[ordered]@{id=[string]$d.DeviceId;read_unc=$r.ReadErrorsUncorrected;write_unc=$r.WriteErrorsUncorrected;read_total=$r.ReadErrorsTotal;write_total=$r.WriteErrorsTotal;wear=$r.Wear;temp=$r.Temperature;hours=$r.PowerOnHours}} })
try { $s=Get-CimInstance -Namespace root\wmi -ClassName MSStorageDriver_FailurePredictData -ErrorAction Stop; $o.smart=@($s | ForEach-Object { $b=$_.VendorSpecific; $a=@(); for($i=2;$i+12 -le $b.Length;$i+=12){ if($b[$i] -ne 0){ $raw=[double]0; for($k=5;$k -ge 0;$k--){ $raw=$raw*256+$b[$i+5+$k] }; $a+=[ordered]@{id=[int]$b[$i];cur=[int]$b[$i+3];worst=[int]$b[$i+4];raw=$raw} } }; [ordered]@{instance=$_.InstanceName;attrs=$a} }) } catch { $o.smart_error=$_.Exception.Message }
$ev=Get-WinEvent -FilterHashtable @{LogName='System';ProviderName=@('disk','Ntfs','Microsoft-Windows-Ntfs','Microsoft-Windows-WHEA-Logger');Level=@(1,2,3);StartTime=(Get-Date).AddDays(-30)} -ErrorAction SilentlyContinue
$o.events=@($ev | Group-Object ProviderName,Id,Level | ForEach-Object {[ordered]@{provider=$_.Group[0].ProviderName;id=$_.Group[0].Id;level=[int]$_.Group[0].Level;count=$_.Count;last=$_.Group[0].TimeCreated.ToUniversalTime().ToString('o')}})
$o.volumes=@(Get-Volume | Where-Object DriveLetter | ForEach-Object {[ordered]@{letter=[string]$_.DriveLetter;health=[string]$_.HealthStatus;status=[string]$_.OperationalStatus}})
$o | ConvertTo-Json -Depth 6 -Compress
"""  # noqa: E501


# ------------------------------------------------------------------ coleta
def _run(cmd: list[str], timeout: float = 90) -> str | None:
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                             errors="replace", **kw)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _product(text: str) -> str:
    m = re.search(r"Prod_([^&\\_]+)", text or "")
    return m.group(1).upper() if m else ""


def normalize_windows(raw: dict) -> dict:
    """Converte a saída do script PowerShell para o formato comum de `analyze`."""
    rel = {str(r.get("id")): r for r in _as_list(raw.get("reliability"))}
    smart = _as_list(raw.get("smart"))
    disks = []
    for d in _as_list(raw.get("disks")):
        r = rel.get(str(d.get("id")))
        disks.append({"name": d.get("name") or "disco", "media": d.get("media") or "", "bus": d.get("bus") or "",
                      "health": d.get("health") or "", "smart": {},
                      "reliability": {k: r.get(k) for k in ("read_unc", "write_unc", "wear", "temp", "hours")}
                      if r else None, "nvme": None})
    for t in smart:
        attrs = {int(a["id"]): {"cur": a.get("cur"), "worst": a.get("worst"), "raw": int(a.get("raw") or 0)}
                 for a in _as_list(t.get("attrs"))}
        prod = _product(t.get("instance", ""))
        target = None
        if len(disks) == 1 and len(smart) == 1:
            target = disks[0]
        elif prod:
            target = next((d for d in disks if prod in (d["name"] or "").upper().replace(" ", "")), None)
        if target is None:
            target = {"name": prod or "disco", "media": "", "bus": "", "health": "", "smart": {},
                      "reliability": None, "nvme": None}
            disks.append(target)
        target["smart"] = attrs
    notes = []
    if raw.get("smart_error") or not smart:
        notes.append("tabela SMART completa indisponível sem administrador; usados os contadores do Windows")
    events = [{"provider": e.get("provider", ""), "id": int(e.get("id", 0)), "count": int(e.get("count", 0)),
               "level": e.get("level"), "last": e.get("last")} for e in _as_list(raw.get("events"))]
    volumes = [{"letter": v.get("letter"), "health": v.get("health") or ""} for v in _as_list(raw.get("volumes"))]
    return {"platform": "windows", "disks": disks, "events": events, "volumes": volumes, "notes": notes}


def normalize_smartctl(reports: list[dict]) -> dict:
    """Converte relatórios `smartctl -a -j` para o formato comum de `analyze`."""
    disks = []
    for r in reports:
        attrs = {int(a["id"]): {"cur": a.get("value"), "worst": a.get("worst"),
                                "raw": int((a.get("raw") or {}).get("value") or 0)}
                 for a in (r.get("ata_smart_attributes") or {}).get("table", [])}
        nv = r.get("nvme_smart_health_information_log")
        passed = (r.get("smart_status") or {}).get("passed")
        disks.append({"name": r.get("model_name") or (r.get("device") or {}).get("name") or "disco",
                      "media": "SSD" if nv or (r.get("rotation_rate") == 0) else "",
                      "bus": (r.get("device") or {}).get("protocol") or "",
                      "health": "" if passed is None else ("Healthy" if passed else "Unhealthy"),
                      "smart": attrs, "reliability": None,
                      "nvme": {"critical_warning": nv.get("critical_warning", 0),
                               "media_errors": nv.get("media_errors", 0),
                               "percentage_used": nv.get("percentage_used", 0),
                               "unsafe_shutdowns": nv.get("unsafe_shutdowns", 0),
                               "temp": nv.get("temperature"), "hours": nv.get("power_on_hours")} if nv else None})
    return {"platform": "linux", "disks": disks, "events": [], "volumes": [], "notes": []}


def collect() -> dict:
    """Lê os sinais de saúde do disco deste computador. Nunca lança exceção."""
    if sys.platform == "win32":
        ps = shutil.which("powershell") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                                        "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        out = _run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS])
        try:
            return normalize_windows(json.loads(out or ""))
        except (ValueError, TypeError, KeyError):
            return {"platform": "windows", "disks": [], "events": [], "volumes": [],
                    "notes": ["não foi possível ler as informações do disco pelo PowerShell"]}
    smartctl = shutil.which("smartctl")
    if not smartctl:
        return {"platform": sys.platform, "disks": [], "events": [], "volumes": [],
                "notes": ["smartctl não encontrado: instale o pacote smartmontools para ler o SMART"]}
    try:
        devs = [d["name"] for d in json.loads(_run([smartctl, "--scan", "-j"], 30) or "{}").get("devices", [])]
        reports = [json.loads(_run([smartctl, "-a", "-j", d], 60) or "{}") for d in devs]
    except (ValueError, TypeError, KeyError):
        reports = []
    res = normalize_smartctl([r for r in reports if r])
    if not res["disks"]:
        res["notes"].append("SMART indisponível (o smartctl costuma exigir administrador)")
    return res


# ------------------------------------------------------------------ análise
def _f(level: str, disk: str, code: str, message: str) -> dict:
    return {"level": level, "disk": disk, "code": code, "message": message}


def _first(smart: dict, ids) -> dict | None:
    for i in ids:
        if i in smart:
            return smart[i]
    return None


def analyze(data: dict) -> dict:
    """Achados por disco e no sistema, estado geral e um veredito com a ação recomendada."""
    findings: list[dict] = []
    summary = []
    for d in data.get("disks", []):
        name, s = d.get("name") or "disco", d.get("smart") or {}
        raw = {i: a["raw"] for i, a in s.items()}
        health = (d.get("health") or "").lower()
        if health in ("unhealthy",):
            findings.append(_f("critical", name, "health", "o sistema classifica o disco como com falha"))
        elif health == "warning":
            findings.append(_f("warn", name, "health", "o sistema classifica o disco com alerta"))
        if raw.get(REPORTED_UNCORRECTABLE, 0) > 0:
            findings.append(_f("critical", name, "uncorrectable",
                               f"{raw[REPORTED_UNCORRECTABLE]} erros não corrigíveis: o disco já perdeu dados"))
        if raw.get(OFFLINE_UNCORRECTABLE, 0) > 0:
            findings.append(_f("critical", name, "offline_uncorrectable",
                               f"{raw[OFFLINE_UNCORRECTABLE]} setores ilegíveis encontrados na verificação interna"))
        if raw.get(PENDING, 0) > 0:
            findings.append(_f("warn", name, "pending", f"{raw[PENDING]} setores instáveis aguardando realocação"))
        if raw.get(REALLOCATED, 0) > 0:
            findings.append(_f("warn", name, "reallocated",
                               f"{raw[REALLOCATED]} setores já trocados por reservas: a mídia está se degradando"))
        if raw.get(UDMA_CRC, 0) > 0:
            findings.append(_f("warn", name, "crc", f"{raw[UDMA_CRC]} erros de comunicação: suspeite do cabo "
                                                     "ou do conector, não do disco"))
        life = s.get(SSD_LIFE_LEFT)
        if life and life.get("cur") is not None and 0 < life["cur"] <= 100:
            if life["cur"] <= 10:
                findings.append(_f("critical", name, "life", f"vida útil restante: {life['cur']}%"))
            elif life["cur"] <= 30:
                findings.append(_f("warn", name, "life", f"vida útil restante: {life['cur']}%"))
        rel = d.get("reliability") or {}
        unc = (rel.get("read_unc") or 0) + (rel.get("write_unc") or 0)
        if unc > 0 and not any(f["code"] == "uncorrectable" and f["disk"] == name for f in findings):
            findings.append(_f("critical", name, "uncorrectable", f"{unc} erros de leitura/gravação não corrigidos"))
        nv = d.get("nvme") or {}
        if nv.get("critical_warning"):
            findings.append(_f("critical", name, "nvme_warning", "o SSD NVMe sinaliza alerta crítico"))
        if nv.get("media_errors"):
            findings.append(_f("critical", name, "media_errors", f"{nv['media_errors']} erros de mídia no NVMe"))
        used = nv.get("percentage_used") if nv else rel.get("wear")
        if used == 0 and (d.get("media") or "").upper() != "SSD":
            used = None  # disco virtual ou HD informa 0 sem medir desgaste
        if used is not None and used >= 70 and not any(f["code"] == "life" and f["disk"] == name for f in findings):
            findings.append(_f("critical" if used >= 90 else "warn", name, "life", f"desgaste: {used}% da vida útil"))
        temp_attr = _first(s, TEMPERATURE)
        temp = rel.get("temp") or nv.get("temp") or (temp_attr["raw"] & 0xFF if temp_attr else None)
        if temp and temp >= 70:
            findings.append(_f("warn", name, "temperature", f"temperatura alta: {temp} °C"))
        loss_attr = _first(s, UNEXPECTED_POWER_LOSS)
        loss = nv.get("unsafe_shutdowns") or (loss_attr["raw"] if loss_attr else 0)
        if loss >= 1000:
            findings.append(_f("info", name, "power_loss", f"{loss} desligamentos bruscos registrados: desligue "
                                                           "pelo sistema e considere um nobreak"))
        hours = rel.get("hours") or nv.get("hours") or raw.get(POWER_ON_HOURS)
        summary.append({"name": name, "media": d.get("media") or "", "health": d.get("health") or "",
                        "power_on_hours": hours, "temperature_c": temp,
                        "life_left_pct": life.get("cur") if life else (100 - used if used is not None else None)})
    for e in data.get("events", []):
        # Só erro (1, 2) e alerta (3). O mesmo id pode ser informativo: Ntfs 98 também diz "volume saudável".
        if e.get("level") is not None and e["level"] not in (1, 2, 3):
            continue
        prov = (e.get("provider") or "").lower().replace("microsoft-windows-", "")
        if prov == "whea-logger":
            level = "critical" if e.get("id") in WHEA_FATAL else "warn"
            findings.append(_f(level, "sistema", "whea", f"{e['count']} erros de hardware registrados (WHEA "
                                                         f"{e['id']}) nos últimos 30 dias"))
            continue
        hit = EVENTS.get((prov, e.get("id")))
        if hit:
            findings.append(_f(hit[0], "sistema", f"event_{prov}_{e['id']}",
                               f"{e['count']}× {hit[1]} nos últimos 30 dias"))
    for v in data.get("volumes", []):
        if v.get("health") and v["health"].lower() != "healthy":
            findings.append(_f("warn", f"unidade {v['letter']}:", "volume",
                               f"o volume está em estado {v['health']}"))
    findings.sort(key=lambda f: -_ORDER[f["level"]])
    worst = max((_ORDER[f["level"]] for f in findings), default=0)
    status = {0: "ok", 1: "warn", 2: "fail"}[worst]
    codes = {f["code"] for f in findings}
    if status == "fail":
        verdict = ("O disco apresenta falhas de hardware e já perdeu ou pode perder dados. Copie o que importa "
                   "para outro dispositivo e troque o disco; os modelos e a instalação podem se corromper.")
    elif codes & {"crc"} and not codes & {"reallocated", "pending"}:
        verdict = "Há erros de comunicação com o disco: verifique o cabo ou o conector antes de trocar o disco."
    elif status == "warn":
        verdict = "O disco mostra sinais de desgaste. Acompanhe com novos diagnósticos e mantenha cópia do que importa."
    elif not data.get("disks"):
        verdict = "Não foi possível ler a saúde do disco neste computador."
    else:
        verdict = "Nenhum sinal de falha no disco."
    return {"status": status, "verdict": verdict, "findings": findings, "disks": summary,
            "notes": data.get("notes", [])}


def check() -> dict:
    """Coleta e analisa."""
    return analyze(collect())


def to_markdown(rep: dict) -> list[str]:
    lines = ["## Saúde do disco", f"- **{rep['verdict']}**"]
    for d in rep["disks"]:
        extra = [x for x in (d["media"], f"saúde do sistema: {d['health']}" if d["health"] else "",
                             f"{d['power_on_hours']} h ligado" if d["power_on_hours"] else "",
                             f"vida restante {d['life_left_pct']}%" if d["life_left_pct"] is not None else "",
                             f"{d['temperature_c']} °C" if d["temperature_c"] else "") if x]
        lines.append(f"- {d['name']}: {', '.join(extra) or 'sem detalhes'}")
    label = {"critical": "FALHA", "warn": "ALERTA", "info": "NOTA"}
    lines += [f"- [{label[f['level']]}] {f['disk']}: {f['message']}" for f in rep["findings"]]
    lines += [f"- Observação: {n}" for n in rep["notes"]]
    return lines
