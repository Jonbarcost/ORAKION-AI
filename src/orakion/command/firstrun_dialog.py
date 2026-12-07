"""Assistente gráfico da primeira execução (M-0003, item 16): o ORAK conduz a preparação automática.

Executa `run_first_run` fora da thread da interface e mostra cada etapa real (hardware, parâmetros, motor,
integridade, modelos, adequação, diagnóstico) à medida que termina. Nada é simulado: o texto vem do resultado
de cada etapa. Em falha, o usuário pode tentar de novo ou continuar mesmo assim (a interface abre com os avisos).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from orakion.command import theme
from orakion.command.orak.state import OrakStateMachine
from orakion.command.orak.widget import OrakWidget

STEPS = [
    ("hardware", "Conhecendo este computador", "Estou identificando processador, memória e disco."),
    ("parametros", "Ajustando ao hardware", "Vou ajustar threads e contexto para não sobrecarregar a memória."),
    ("motor", "Verificando o motor local", "Conferindo o motor de inferência llama.cpp."),
    ("integridade", "Conferindo a integridade dos modelos", "Calculando as assinaturas dos modelos. Pode levar "
                                                              "alguns minutos."),
    ("modelos", "Registrando os modelos", "Registrando os modelos no catálogo local."),
    ("adequacao", "Escolhendo o que cabe na memória", "Escolhendo qual modelo usar em cada situação."),
    ("diagnostico", "Diagnóstico final", "Fazendo o diagnóstico final."),
]
ICON = {"ok": "✓", "aviso": "!", "falha": "✕", "run": "…", "wait": "○"}
COLOR = {"ok": "#6FCF97", "aviso": "#F2C94C", "falha": theme.ACCENT, "run": theme.TEXT, "wait": theme.MUTED}


class FirstRunDialog(QDialog):
    step_done = Signal(str, str, str)

    def __init__(self, home: Path, parent=None, *, runner=None, reduced_motion: bool = False):
        super().__init__(parent)
        self.setWindowTitle("ORAKION AI — Primeira execução")
        self.setObjectName("firstrun")
        self.setMinimumSize(640, 460)
        self.home = home
        self._runner = runner
        self.result_data = None
        self.machine = OrakStateMachine()
        self.orak = OrakWidget(self.machine, height=96, reduced_motion=reduced_motion)
        self.say = QLabel("Olá! Eu sou o ORAK. Vou preparar a ORAKION AI para este computador — sem internet e "
                          "sem configuração técnica.")
        self.say.setObjectName("firstrun_say")
        self.say.setWordWrap(True)
        head = QHBoxLayout()
        head.addWidget(self.orak, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(self.say, 1)
        self.list = QListWidget()
        self.list.setObjectName("firstrun_steps")
        self.list.setAccessibleName("Etapas da preparação")
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items: dict[str, QListWidgetItem] = {}
        for key, label, _ in STEPS:
            it = QListWidgetItem(f"{ICON['wait']}  {label}")
            it.setForeground(Qt.GlobalColor.gray)
            self.items[key] = it
            self.list.addItem(it)
        self.retry = QPushButton("Tentar novamente")
        self.retry.clicked.connect(self.start)
        self.skip = QPushButton("Continuar mesmo assim")
        self.skip.clicked.connect(self.accept)
        self.go = QPushButton("Começar")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.accept)
        for b in (self.retry, self.skip, self.go):
            b.setVisible(False)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.retry)
        bottom.addWidget(self.skip)
        bottom.addWidget(self.go)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.addLayout(head)
        lay.addWidget(self.list, 1)
        lay.addLayout(bottom)
        self.step_done.connect(self._on_step)

    def _set(self, key: str, status: str, detail: str = "") -> None:
        it = self.items.get(key)
        if it is None:
            return
        label = next(lbl for k, lbl, _ in STEPS if k == key)
        it.setText(f"{ICON[status]}  {label}" + (f"\n      {detail}" if detail else ""))
        from PySide6.QtGui import QColor

        it.setForeground(QColor(COLOR[status]))
        it.setData(Qt.ItemDataRole.AccessibleTextRole, f"{label}: {status}. {detail}")

    def _next_after(self, key: str) -> str | None:
        keys = [k for k, _, _ in STEPS]
        return keys[keys.index(key) + 1] if key in keys and keys.index(key) + 1 < len(keys) else None

    def _on_step(self, name: str, status: str, detail: str) -> None:
        self._set(name, status, detail)
        nxt = self._next_after(name)
        if nxt and status != "falha":
            self._set(nxt, "run")
            self.machine.on_core_event({"type": "status", "text": next(t for k, _, t in STEPS if k == nxt)})
            self.say.setText(next(t for k, _, t in STEPS if k == nxt))

    def start(self) -> None:
        from orakion.command.app import run_job
        from orakion.setup.firstrun import run_first_run

        for b in (self.retry, self.skip, self.go):
            b.setVisible(False)
        for key, _, _ in STEPS:
            self._set(key, "wait")
        self._set("hardware", "run")
        self.machine.on_core_event({"type": "task", "task_id": "firstrun"})
        self.machine.on_core_event({"type": "status", "text": STEPS[0][2]})
        runner = self._runner or (lambda on_step: run_first_run(self.home, on_step=on_step))
        run_job(self, lambda _progress: runner(self.step_done.emit), self._finished, self._failed)

    def _finished(self, res) -> None:
        self.result_data = res
        for key, _, _ in STEPS:  # etapas que não rodaram (ex.: sem pacote, integridade pulada)
            if self.items[key].text().startswith(ICON["run"]) or self.items[key].text().startswith(ICON["wait"]):
                self._set(key, "wait", "não necessária")
        if res.done:
            warn = any(s["status"] == "aviso" for s in res.steps)
            self.machine.on_core_event({"type": "done", "status": "succeeded", "metrics": {}})
            self.say.setText("Tudo pronto! " + ("Há avisos acima: a ORAKION AI funciona, mas com limitações neste "
                                                "computador." if warn else "Pode começar a conversar."))
            self.go.setVisible(True)
            self.go.setFocus()
        else:
            failed = next((s for s in res.steps if s["status"] == "falha"), {"detail": ""})
            self.machine.on_core_event({"type": "done", "status": "failed"})
            self.say.setText(f"Encontrei um problema: {failed['detail']}")
            self.retry.setVisible(True)
            self.skip.setVisible(True)

    def _failed(self, msg: str) -> None:
        self.machine.on_core_event({"type": "error", "code": "primeira_execucao", "message": msg})
        self.say.setText(f"Não consegui concluir a preparação: {msg}")
        self.retry.setVisible(True)
        self.skip.setVisible(True)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if self.result_data is None and not self.retry.isVisible():
            from PySide6.QtCore import QTimer

            QTimer.singleShot(300, self.start)
