"""Utilidades comuns: IDs estáveis e tempo UTC."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import uuid


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def utc_now() -> str:
    """Timestamp UTC ISO-8601 com milissegundos e sufixo Z (armazenamento)."""
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def to_local_display(ts: str) -> str:
    """Converte timestamp UTC armazenado para exibição no timezone local."""
    dt = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt.astimezone().strftime("%d/%m/%Y %H:%M:%S %Z")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_file(path, chunk: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def restrict_to_owner(path) -> bool:
    """Restringe o acesso a `path` ao usuário atual.

    POSIX: modo 0600 (arquivo) / 0700 (pasta). Windows: o modo POSIX não se aplica; a herança de ACL é removida e
    só o usuário atual recebe controle total (icacls). Retorna True se a restrição foi aplicada.
    """
    import os
    import subprocess
    import sys
    from pathlib import Path

    p = Path(path)
    if sys.platform != "win32":
        try:
            os.chmod(p, 0o700 if p.is_dir() else 0o600)
            return True
        except OSError:
            return False
    user = os.environ.get("USERNAME")
    if not user:
        return False
    grant = f"{user}:(OI)(CI)F" if p.is_dir() else f"{user}:F"
    try:
        r = subprocess.run(["icacls", str(p), "/inheritance:r", "/grant:r", grant], capture_output=True,
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
