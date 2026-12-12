"""Classificador determinístico de risco de comandos (ADR-0014). Não usa o modelo: regras fixas e auditáveis.

Níveis, do mais leve ao mais grave:
- leitura: só consulta (Get-*, ipconfig, ping, df, smartctl -a…);
- alteracao: muda configuração reversível (serviço, plano de energia, DNS, reiniciar);
- profunda: disco, rede, registro, drivers, contas, firewall, boot, downloads, execução ofuscada;
- destrutiva: perde dados ou pode deixar o sistema sem iniciar (formatar, apagar partição, limpar disco).

Um comando composto (; | && || quebra de linha) vale pelo trecho mais grave. Comando desconhecido nunca é tratado
como leitura: o mínimo é `alteracao`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LEVELS = ("leitura", "alteracao", "profunda", "destrutiva")
RANK = {lv: i for i, lv in enumerate(LEVELS)}

DESTRUCTIVE = [
    r"\bformat-volume\b", r"(^|[\s;&|(])format(\.com)?\s+([a-z]:|/)",
    r"\bclear-disk\b", r"\bremove-partition\b", r"\binitialize-disk\b", r"\bdiskpart\b",
    r"\breset-physicaldisk\b", r"\bremove-(virtualdisk|storagepool|physicaldisk)\b",
    r"\bdel\b.*\s/s\b", r"\b(rd|rmdir)\b.*\s/s\b", r"\bremove-item\b.*-recurse", r"\brm\s+-[a-z]*r[a-z]*f?",
    r"\bmkfs(\.\w+)?\b", r"\bdd\b.*\bof=", r"\bwipefs\b", r"\bshred\b", r"\bbcdedit\b.*/delete",
    r"\bcipher\b.*/w", r"\bvssadmin\b.*\bdelete\b", r"\bsdelete\b", r"\breg\b\s+delete\s+hklm",
    r"\bremove-item\b.*hklm:", r"\bblkdiscard\b", r"\bfdisk\b.*\bd\b",
]
DEEP = [
    r"\b(set|new|remove)-netipaddress\b", r"\bset-dnsclientserveraddress\b", r"\bnetsh\b",
    r"\b(disable|enable)-netadapter\b",
    r"\bset-disk\b", r"\boptimize-volume\b", r"\bdefrag\b", r"\bchkdsk\b.*/[fr]\b", r"\brepair-volume\b",
    r"\bbcdedit\b", r"\bbootrec\b", r"\bbcdboot\b", r"\breg\b\s+(add|import)\b", r"\bset-itemproperty\b.*hk(lm|cu):",
    r"\bnew-itemproperty\b", r"\bsc(\.exe)?\s+(config|delete|create)\b", r"\bnew-(virtualdisk|storagepool|partition)\b",
    r"\b(add|set)-(physicaldisk|storagepool|virtualdisk)\b", r"\bdism\b.*/(restorehealth|online\s+/remove|add-)",
    r"\bsfc\b.*/scannow", r"\b(iptables|nft|ufw|firewall-cmd)\b", r"\bnew-netfirewallrule\b", r"\bset-netfirewall",
    r"\bmount\b", r"\bumount\b", r"\bparted\b", r"\bfdisk\b", r"\b(useradd|usermod|userdel|passwd)\b",
    r"\bnet\s+(user|localgroup)\b", r"\b(icacls|takeown|chown|chmod)\b", r"\bset-executionpolicy\b",
    r"\binvoke-(expression|webrequest|restmethod)\b", r"\biex\b", r"\b(curl|wget|start-bitstransfer)\b",
    r"-enc(odedcommand)?\b", r"\bdriverquery\b.*/delete", r"\bpnputil\b", r"\bupdate-mpsignature\b",
    r"\bsystemctl\s+(enable|disable|mask)\b", r"\bset-mppreference\b", r"\bnew-service\b", r"\bset-service\b",
]
READ = [
    r"^get-\w+", r"^test-\w+", r"^measure-\w+", r"^(select|where|sort|format|group)-object\b", r"^out-string\b",
    r"^format-(table|list)\b", r"^(select|where)\b", r"^ipconfig(\s+/all)?$", r"^ping\b", r"^tracert\b",
    r"^traceroute\b", r"^nslookup\b", r"^whoami\b", r"^hostname\b", r"^systeminfo\b", r"^(dir|ls|type|cat|more)\b",
    r"^netstat\b", r"^arp\s+-a\b", r"^route\s+print\b", r"^chkdsk(\s+[a-z]:)?$", r"^dism\b.*/(checkhealth|scanhealth)",
    r"^sfc\b.*/verifyonly", r"^powercfg\s+/(query|list|l|q|getactivescheme|a)\b", r"^wmic\b.*\bget\b",
    r"^(df|du|free|uptime|uname|lsblk|lscpu|lsusb|lspci|ps|top\s+-b|id|env|date|w|who)\b",
    r"^ip\s+(a|addr|address|r|route|link)(\s+show)?\b", r"^ss\b", r"^journalctl\b", r"^dmesg\b",
    r"^smartctl\s+(-a|-i|-h|-x|--all|--info|--health)\b", r"^grep\b", r"^head\b", r"^tail\b", r"^wc\b",
    r"^echo\b", r"^findstr\b", r"^tasklist\b", r"^query\s+user\b", r"^getmac\b", r"^ver$", r"^pwd$",
    r"^resolve-dnsname\b", r"^cd\b",
]


@dataclass
class Assessment:
    level: str
    admin: bool
    reasons: list[str] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)

    @property
    def reversible(self) -> bool:
        return RANK[self.level] <= RANK["alteracao"]


_SPLIT = re.compile(r"\s*(?:;|&&|\|\||\|(?!\|)|\r?\n)\s*")
ADMIN_HINTS = [r"hklm", r"\bbcdedit\b", r"\bdiskpart\b", r"\bnetsh\b", r"-disk\b", r"-partition\b", r"-volume\b",
               r"\bsfc\b", r"\bdism\b", r"\bchkdsk\b.*/", r"\bsc(\.exe)?\s", r"-service\b", r"\bsudo\b",
               r"\bsystemctl\b", r"-netipaddress\b", r"netadapter", r"\bpnputil\b", r"firewall"]


# (expressão).Propriedade, [0] e contas simples: só leitura de propriedade, sem chamar métodos (sem parênteses).
_WRAPPED = re.compile(r"^\$?\((.+)\)((?:\.[a-z_]\w*|\[\d+\]|\s*[*/+\-]\s*[\d.]+(?:kb|mb|gb|tb)?)*)\s*$",
                      re.IGNORECASE | re.DOTALL)


def _unwrap(cmd: str) -> str:
    """`(Get-Volume C).SizeRemaining/1GB` → `Get-Volume C`. Só desembrulha se os parênteses internos fecham."""
    for _ in range(3):
        m = _WRAPPED.match(cmd.strip())
        if not m:
            break
        inner = m.group(1)
        depth = 0
        for ch in inner:
            depth += (ch == "(") - (ch == ")")
            if depth < 0:
                break
        if depth != 0:
            break
        cmd = inner
    return cmd.strip()


def classify(command: str) -> Assessment:
    cmd = _unwrap((command or "").strip())
    if not cmd:
        return Assessment("leitura", False, ["comando vazio"], [])
    parts = [p for p in _SPLIT.split(cmd) if p.strip()]
    worst = "leitura"
    reasons: list[str] = []
    for part in parts:
        p = part.strip().lower()
        lv, why = _part_level(p)
        reasons.append(f"{part.strip()[:60]} → {lv}" + (f" ({why})" if why else ""))
        if RANK[lv] > RANK[worst]:
            worst = lv
    low = cmd.lower()
    admin = any(re.search(h, low) for h in ADMIN_HINTS) and RANK[worst] >= RANK["alteracao"]
    return Assessment(worst, admin, reasons, parts)


def _part_level(p: str) -> tuple[str, str]:
    p = re.sub(r"^(sudo|powershell(\.exe)?\s+(-\w+\s+)*-command|cmd(\.exe)?\s+/c)\s+", "", p).strip(" '\"")
    for pat in DESTRUCTIVE:
        if re.search(pat, p):
            return "destrutiva", pat
    for pat in DEEP:
        if re.search(pat, p):
            return "profunda", pat
    for pat in READ:
        if re.search(pat, p):
            return "leitura", ""
    return "alteracao", "comando não reconhecido como só leitura"
