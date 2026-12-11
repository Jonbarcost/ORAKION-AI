"""Política de execução editável pelo proprietário (ADR-0014): `ORAKION_HOME/policy/comandos.toml`.

Para cada nível de risco: direto | confirmar | confirmar_digitando | bloquear. Listas de permissão e de bloqueio
por padrão (regex) se sobrepõem ao nível. O modelo NUNCA altera a política: não existe ferramenta para isso.
Cada mudança feita pela interface ou pela CLI é versionada (cópia da versão anterior) e auditada.
"""

from __future__ import annotations

import re
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from orakion.actions.risk import LEVELS, Assessment

DECISIONS = ("direto", "confirmar", "confirmar_digitando", "bloquear")

PROFILES: dict[str, dict[str, str]] = {
    "Padrão": {"leitura": "direto", "alteracao": "confirmar", "profunda": "confirmar", "destrutiva": "bloquear"},
    "Técnico": {"leitura": "direto", "alteracao": "confirmar", "profunda": "confirmar",
                "destrutiva": "confirmar_digitando"},
    # PC dedicado do proprietário: tudo é permitido, mas o irreversível ainda pede a palavra digitada
    "Laboratório": {"leitura": "direto", "alteracao": "direto", "profunda": "confirmar",
                    "destrutiva": "confirmar_digitando"},
}
DEFAULT_PROFILE = "Técnico"
TYPED_WORD = "EXECUTAR"


@dataclass
class Policy:
    profile: str = DEFAULT_PROFILE
    levels: dict[str, str] = field(default_factory=lambda: dict(PROFILES[DEFAULT_PROFILE]))
    allow: list[str] = field(default_factory=list)  # regex: executa direto (mas destrutiva ainda confirma)
    block: list[str] = field(default_factory=list)  # regex: sempre bloqueia
    timeout_s: int = 600
    enabled: bool = True
    elevate: bool = True  # comando que exige administrador abre o UAC do Windows (o usuário ainda decide lá)

    def decide(self, command: str, a: Assessment) -> tuple[str, str]:
        low = command.lower()
        for pat in self.block:
            if re.search(pat, low):
                return "bloquear", f"lista de bloqueio: {pat}"
        dec = self.levels.get(a.level, "confirmar")
        for pat in self.allow:
            if re.search(pat, low) and a.level != "destrutiva":
                return "direto", f"lista de permissão: {pat}"
        return dec, f"perfil {self.profile}, nível {a.level}"

    def to_toml(self) -> str:
        lines = ["# Política de comandos do ORAKION (ADR-0014). Editável só pelo proprietário.",
                 "# Decisões: direto | confirmar | confirmar_digitando | bloquear", "",
                 f'perfil = "{self.profile}"', f"habilitado = {str(self.enabled).lower()}",
                 f"tempo_limite_s = {self.timeout_s}",
                 f"elevar_administrador = {str(self.elevate).lower()}", "", "[niveis]"]
        lines += [f'{lv} = "{self.levels[lv]}"' for lv in LEVELS]
        lines += ["", "[listas]",
                  "permitir = [" + ", ".join(f"'{p}'" for p in self.allow) + "]",
                  "bloquear = [" + ", ".join(f"'{p}'" for p in self.block) + "]", ""]
        return "\n".join(lines)


def policy_path(home: Path) -> Path:
    return home / "policy" / "comandos.toml"


def load(home: Path) -> Policy:
    p = policy_path(home)
    if not p.is_file():
        return Policy()
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    pol = Policy(profile=str(data.get("perfil", DEFAULT_PROFILE)))
    pol.levels = dict(PROFILES.get(pol.profile, PROFILES[DEFAULT_PROFILE]))
    for lv, dec in (data.get("niveis") or {}).items():
        if lv in LEVELS and dec in DECISIONS:
            pol.levels[lv] = dec
    lists = data.get("listas") or {}
    pol.allow = [str(x) for x in lists.get("permitir", [])]
    pol.block = [str(x) for x in lists.get("bloquear", [])]
    pol.timeout_s = int(data.get("tempo_limite_s", 600))
    pol.enabled = bool(data.get("habilitado", True))
    pol.elevate = bool(data.get("elevar_administrador", True))
    for pat in pol.allow + pol.block:
        re.compile(pat)  # regex inválida falha aqui, não na hora de decidir
    return pol


def save(home: Path, pol: Policy, audit=None, actor: str = "proprietario") -> Path:
    """Grava a política mantendo a versão anterior (desfazer) e registra na auditoria."""
    p = policy_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    prev = None
    if p.is_file():
        n = len(list(p.parent.glob("comandos.v*.toml"))) + 1
        prev = p.parent / f"comandos.v{n}.toml"
        shutil.copy2(p, prev)
    p.write_text(pol.to_toml(), encoding="utf-8")
    if audit is not None:
        audit.record(actor=actor, action="policy.changed", resource=str(p),
                     detail={"profile": pol.profile, "levels": pol.levels, "allow": pol.allow, "block": pol.block,
                             "previous": str(prev) if prev else None})
    return p
