"""Registro de falhas do programa (ORA-4).

- Exceções não tratadas (thread principal e demais threads) vão para `logs/crash-<data>.log` com o rastro.
- Falhas nativas (violação de acesso, falha dentro do Qt ou de uma DLL) são gravadas pelo `faulthandler`
  em `logs/faults.log`, que fica aberto durante toda a execução.
- Um marcador `logs/session.running` é criado ao iniciar e apagado no encerramento normal. Se ele existir na
  abertura seguinte, a sessão anterior terminou de forma abrupta (falha, falta de memória, energia): o
  programa avisa e indica onde estão os registros.

Nada sai do computador: os registros ficam só na pasta de dados do ORAKION.
"""

from __future__ import annotations

import faulthandler
import json
import sys
import threading
import traceback
from datetime import UTC, datetime
from pathlib import Path

MARKER = "session.running"
FAULTS = "faults.log"

_fault_file = None


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def write_crash(logs_dir: Path, exc_type, exc, tb, where: str = "main") -> Path:
    logs_dir.mkdir(parents=True, exist_ok=True)
    p = logs_dir / f"crash-{_stamp()}.log"
    from orakion import __version__

    text = "".join(traceback.format_exception(exc_type, exc, tb))
    p.write_text(f"ORAKION {__version__} · {where} · {datetime.now(UTC).isoformat()}\n\n{text}",
                 encoding="utf-8")
    return p


def previous_session_crashed(logs_dir: Path) -> dict | None:
    """Informação sobre a sessão anterior, se ela não terminou normalmente."""
    m = logs_dir / MARKER
    if not m.is_file():
        return None
    try:
        info = json.loads(m.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        info = {}
    crashes = sorted(logs_dir.glob("crash-*.log"))
    faults = logs_dir / FAULTS
    info["crash_log"] = str(crashes[-1]) if crashes else None
    info["faults_log"] = str(faults) if faults.is_file() and faults.stat().st_size > 0 else None
    return info


def install(logs_dir: Path) -> dict | None:
    """Ativa os registros e devolve o aviso sobre a sessão anterior (ou None)."""
    global _fault_file
    logs_dir.mkdir(parents=True, exist_ok=True)
    prev = previous_session_crashed(logs_dir)
    faults = logs_dir / FAULTS
    if faults.is_file() and faults.stat().st_size > 512 * 1024:
        faults.replace(logs_dir / f"faults-{_stamp()}.log")
    _fault_file = open(faults, "a", encoding="utf-8")  # noqa: SIM115 - aberto durante toda a execução
    faulthandler.enable(_fault_file, all_threads=True)

    prev_hook = sys.excepthook

    def hook(t, e, tb):
        try:
            write_crash(logs_dir, t, e, tb, "thread principal")
        finally:
            prev_hook(t, e, tb)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        write_crash(logs_dir, args.exc_type, args.exc_value, args.exc_traceback,
                    f"thread {getattr(args.thread, 'name', '?')}")

    sys.excepthook = hook
    threading.excepthook = thread_hook
    from orakion import __version__

    (logs_dir / MARKER).write_text(json.dumps({"started": datetime.now(UTC).isoformat(),
                                               "version": __version__}), encoding="utf-8")
    return prev


def clean_exit(logs_dir: Path) -> None:
    """Encerramento normal: remove o marcador de sessão."""
    try:
        (logs_dir / MARKER).unlink(missing_ok=True)
    except OSError:
        pass
