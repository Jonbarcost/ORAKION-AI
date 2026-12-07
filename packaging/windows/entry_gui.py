"""Ponto de entrada do ORAKION AI (interface) no executável congelado.

Sem console (console=False), um erro na inicialização sumiria sem rastro. Exceções não tratadas e mensagens fatais
do Qt vão para logs/gui-falhas.log em ORAKION_HOME (só neste computador), para o Diagnóstico e o suporte.
"""
import os
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path


def _crash_log() -> Path:
    from orakion.config import default_home

    home = Path(os.environ["ORAKION_HOME"]) if os.environ.get("ORAKION_HOME") else default_home()
    p = home / "logs" / "gui-falhas.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _write(text: str) -> None:
    try:
        with _crash_log().open("a", encoding="utf-8") as f:
            f.write(f"[{datetime.now(UTC).isoformat()}] {text}\n")
    except OSError:
        pass


def _hook(exc_type, exc, tb):
    _write("".join(traceback.format_exception(exc_type, exc, tb)))


if __name__ == "__main__":
    sys.excepthook = _hook
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        def _qt(mode, _ctx, msg):
            if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                _write(f"Qt: {msg}")

        qInstallMessageHandler(_qt)
        from orakion.command.app import main

        code = main()
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 - registra qualquer falha de inicialização antes de sair
        _hook(*sys.exc_info())
        code = 1
    sys.exit(code)
