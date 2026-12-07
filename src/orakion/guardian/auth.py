"""Autenticação local do gateway: token aleatório em arquivo com permissão 0600.

RBAC completo, usuários múltiplos e expiração/revogação de tokens são da F7 (Central/Client).
Nesta versão o gateway aceita somente loopback e um único usuário local (papel owner).
"""

from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path


def token_path(secrets_dir: Path) -> Path:
    return secrets_dir / "gateway.token"


def load_or_create_token(secrets_dir: Path) -> str:
    p = token_path(secrets_dir)
    if p.is_file():
        return p.read_text(encoding="utf-8").strip()
    secrets_dir.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(tok)
    return tok


def rotate_token(secrets_dir: Path) -> str:
    p = token_path(secrets_dir)
    if p.exists():
        p.unlink()
    return load_or_create_token(secrets_dir)


def check_bearer(header_value: str | None, expected: str) -> bool:
    if not header_value or not header_value.lower().startswith("bearer "):
        return False
    return hmac.compare_digest(header_value[7:].strip().encode(), expected.encode())
