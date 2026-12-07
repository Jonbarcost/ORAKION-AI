"""Manifesto de integridade da instalação: SHA-256 de cada arquivo do aplicativo (gerado no build)."""

from __future__ import annotations

import json
from pathlib import Path

from orakion.util import sha256_file

NAME = "INSTALL_MANIFEST.json"
SKIP = {NAME, "Desinstalar ORAKION AI.exe"}


def build_manifest(app_dir: Path, version: str) -> dict:
    files = {}
    for p in sorted(app_dir.rglob("*")):
        if p.is_file() and p.name not in SKIP and "models" not in p.relative_to(app_dir).parts[:1]:
            files[p.relative_to(app_dir).as_posix()] = {"sha256": sha256_file(p), "size": p.stat().st_size}
    man = {"format": "orakion-install-manifest/1", "version": version, "files": files}
    (app_dir / NAME).write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
    return man


def verify_install(app_dir: Path) -> list[dict]:
    """Confere cada arquivo listado. Retorna apenas os problemas (lista vazia = íntegro)."""
    man = json.loads((app_dir / NAME).read_text(encoding="utf-8"))
    bad = []
    for rel, info in man["files"].items():
        p = app_dir / rel
        if not p.is_file():
            bad.append({"file": rel, "status": "ausente"})
        elif p.stat().st_size != info["size"] or sha256_file(p) != info["sha256"]:
            bad.append({"file": rel, "status": "diverge"})
    return bad
