"""ORAKION COMMAND — aplicativo desktop nativo (PySide6).

F1: chat com streaming e cancelamento, histórico pesquisável, modelos, infraestrutura.
Itens do menu ainda não implementados aparecem desabilitados como "Planejado" (nunca simulados).
Logo oficial ainda não recebido: usa marcador provisório identificado (ver assets/branding/README.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from orakion import PRODUCT_NAME, __version__
from orakion.core.modes import MODES
from orakion.errors import OrakionError
from orakion.inference.base import CancelToken
from orakion.storage.db import LOCAL_USER_ID
from orakion.util import to_local_display

NAVY = "#0B1426"
PANEL = "#0F1B31"
BORDER = "#1E2B45"
TEXT = "#E6EDF7"
MUTED = "#8C9BB5"
ACCENT = "#3D7BFF"

STYLE = f"""
QWidget {{ background: {NAVY}; color: {TEXT}; font-size: 14px; }}
QListWidget#nav {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding: 6px; }}
QListWidget#nav::item {{ padding: 9px 12px; border-radius: 6px; }}
QListWidget#nav::item:selected {{ background: #16264A; color: {TEXT}; }}
QListWidget#nav::item:disabled {{ color: #4A5874; }}
QTextBrowser, QPlainTextEdit, QLineEdit, QTableWidget, QListWidget {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px;
    selection-background-color: #24407A; }}
QPushButton {{ background: #16264A; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 16px; }}
QPushButton:hover {{ background: #1C3160; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; }}
QPushButton:disabled {{ color: #4A5874; background: {PANEL}; }}
QComboBox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 10px; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; padding: 6px; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#brand {{ font-size: 18px; font-weight: 600; letter-spacing: 3px; }}
"""

NAV_ITEMS = [
    ("Nova Sessão", "chat", None), ("Inteligência", None, "F4"), ("Histórico", "history", None),
    ("Projetos", None, "F6"), ("Conhecimento", None, "F3"), ("Memória", None, "F3"), ("Agentes", None, "F4"),
    ("Automações", None, "F6"), ("Criação", None, "F5"), ("Modelos", "models", None), ("Laboratório", None, "F9"),
    ("Infraestrutura", "infra", None), ("Configurações", None, "F2"),
]


class ChatWorker(QObject):
    event = Signal(dict)
    finished = Signal()

    def __init__(self, ctx, text, session_id, mode, token):
        super().__init__()
        self.ctx, self.text, self.session_id, self.mode, self.token = ctx, text, session_id, mode, token

    def run(self):
        try:
            for ev in self.ctx.chat.chat(self.text, session_id=self.session_id, mode=self.mode, cancel=self.token):
                self.event.emit(ev)
        except OrakionError as e:
            self.event.emit({"type": "error", "code": e.code, "message": e.message})
        except Exception as e:  # noqa: BLE001
            self.event.emit({"type": "error", "code": "ORK_INTERNAL", "message": f"{type(e).__name__}: {e}"})
        finally:
            self.finished.emit()


class ChatPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.session_id: str | None = None
        self.messages: list[dict] = []
        self.token: CancelToken | None = None
        self.thread: QThread | None = None

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setAccessibleName("Conversa")
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Escreva sua mensagem… (Ctrl+Enter envia, Esc cancela)")
        self.input.setFixedHeight(96)
        self.input.setAccessibleName("Mensagem")
        self.mode = QComboBox()
        for key, m in MODES.items():
            self.mode.addItem(m.label if m.implemented else f"{m.label} (Planejado)", key)
            if not m.implemented:
                self.mode.model().item(self.mode.count() - 1).setEnabled(False)
        self.mode.setCurrentIndex(list(MODES).index(win.ctx.config.default_mode))
        self.mode.setAccessibleName("Modo cognitivo")
        self.attach = QPushButton("Anexos")
        self.attach.setEnabled(False)
        self.attach.setToolTip("Planejado (F2/F3)")
        self.voice = QPushButton("Voz")
        self.voice.setEnabled(False)
        self.voice.setToolTip("Planejado (F5)")
        self.send_btn = QPushButton("Enviar")
        self.send_btn.setObjectName("primary")
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setEnabled(False)
        self.send_btn.clicked.connect(self.send)
        self.cancel_btn.clicked.connect(self.cancel)
        self.meta = QLabel("")
        self.meta.setObjectName("muted")

        bar = QHBoxLayout()
        for w in (self.attach, self.voice, self.mode):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.meta)
        bar.addWidget(self.cancel_btn)
        bar.addWidget(self.send_btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(self.view, 1)
        lay.addWidget(self.input)
        lay.addLayout(bar)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(60)
        self._render_timer.timeout.connect(self.render)

        send_sc = QAction(self)
        send_sc.setShortcut(QKeySequence("Ctrl+Return"))
        send_sc.triggered.connect(self.send)
        self.addAction(send_sc)
        cancel_sc = QAction(self)
        cancel_sc.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        cancel_sc.triggered.connect(self.cancel)
        self.addAction(cancel_sc)
        self.render()

    def new_session(self):
        if self.token:
            return
        self.session_id = None
        self.messages = []
        self.meta.setText("")
        self.render()

    def load_session(self, session_id: str):
        if self.token:
            return
        self.session_id = session_id
        self.messages = [{"role": m["role"], "content": m["content"], "status": m["status"]}
                         for m in self.win.ctx.sessions.messages(session_id, LOCAL_USER_ID)]
        self.render()

    def render(self):
        if not self.messages:
            md = (f"## {PRODUCT_NAME}\n\nInteligência local e offline. Nada sai deste computador.\n\n"
                  "Escolha o modo e envie uma mensagem para iniciar.")
        else:
            blocks = []
            for m in self.messages:
                who = "Você" if m["role"] == "user" else "ORAKION AI"
                tag = {"cancelled": " — _cancelada_", "failed": " — _falhou_", "streaming": " — _gerando…_"}.get(
                    m.get("status"), "")
                src = ""
                if m.get("citations"):
                    flag = {"fail": " ⚠ citação inválida", "warn": " ⚠ verificar"}.get(m.get("verification"), "")
                    src = "\n\n_Fontes: " + "; ".join(
                        f"[{c['label']}] {c['title']}" + (f" › {c['heading']}" if c.get("heading") else "")
                        for c in m["citations"]) + f"_{flag}"
                blocks.append(f"**{who}**{tag}\n\n{m['content'] or '…'}{src}")
            md = "\n\n---\n\n".join(blocks)
        doc = QTextDocument()
        doc.setDefaultStyleSheet(f"body {{ color: {TEXT}; }} code, pre {{ background: #0A1222; }}")
        # Markdown sanitizado: HTML embutido nas respostas não é interpretado.
        doc.setMarkdown(md, QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                        | QTextDocument.MarkdownFeature.MarkdownNoHTML)
        self.view.setDocument(doc)
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.token:
            return
        self.input.clear()
        self.messages.append({"role": "user", "content": text, "status": "complete"})
        self.messages.append({"role": "assistant", "content": "", "status": "streaming"})
        self.render()
        self.token = CancelToken()
        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.thread = QThread(self)
        self.worker = ChatWorker(self.win.ctx, text, self.session_id, self.mode.currentData(), self.token)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.event.connect(self.on_event)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self.on_finished)
        self.thread.start()

    def cancel(self):
        if self.token:
            self.token.cancel("user")
            self.meta.setText("Cancelando…")

    def on_event(self, ev: dict):
        t = ev["type"]
        last = self.messages[-1]
        if t == "task":
            self.session_id = ev["session_id"]
        elif t == "delta":
            last["content"] += ev["text"]
            if not self._render_timer.isActive():
                self._render_timer.start()
        elif t in ("status", "notice"):
            self.meta.setText(ev["text"])
        elif t == "route":
            self.meta.setText(f"{ev['model']} · {ev['device']}" + (" · raciocínio" if ev.get("thinking") else ""))
            self.meta.setToolTip(ev["reason"])
        elif t == "reasoning":
            self.meta.setText(f"Raciocinando… {ev['chars']} caracteres")
        elif t == "context":
            last["citations"] = ev["citations"]
        elif t == "verification":
            last["verification"] = ev["status"]
            if ev["status"] != "ok":
                self.meta.setToolTip(f"Verificação de citações: {ev['status']} (inválidas: {ev['invalid']})")
        elif t == "done":
            last["status"] = "complete" if ev["status"] == "succeeded" else ev["status"]
            mt = ev.get("metrics") or {}
            if mt:
                self.meta.setText(f"{mt.get('completion_tokens')} tokens · {mt.get('tokens_per_s')} tok/s · "
                                  f"TTFT {mt.get('ttft_ms')} ms")
                self.win.update_status(tps=mt.get("tokens_per_s"))
            else:
                self.meta.setText("Cancelada")
            self.render()
        elif t == "error":
            last["status"] = "failed"
            last["content"] = last["content"] or f"Erro {ev['code']}: {ev['message']}"
            self.meta.setText(ev["code"])
            self.render()

    def on_finished(self):
        self.token = None
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.win.update_status()
        self.win.history_page.refresh()


class HistoryPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar no histórico…")
        self.search.returnPressed.connect(self.refresh)
        self.list = QListWidget()
        self.list.itemActivated.connect(self.open)
        self.list.itemDoubleClicked.connect(self.open)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("Histórico")
        title.setObjectName("brand")
        lay.addWidget(title)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        self.refresh()

    def refresh(self):
        self.list.clear()
        q = self.search.text().strip()
        if q:
            for r in self.win.ctx.sessions.search(LOCAL_USER_ID, q):
                it = QListWidgetItem(f"{r['title']}\n   {r['snippet']}")
                it.setData(Qt.ItemDataRole.UserRole, r["session_id"])
                self.list.addItem(it)
        else:
            for s in self.win.ctx.sessions.list(LOCAL_USER_ID, limit=200):
                it = QListWidgetItem(f"{s['title']}\n   {to_local_display(s['updated_at'])} · {s['message_count']}"
                                     " mensagens")
                it.setData(Qt.ItemDataRole.UserRole, s["id"])
                self.list.addItem(it)

    def open(self, item):
        self.win.chat_page.load_session(item.data(Qt.ItemDataRole.UserRole))
        self.win.show_page("chat")


class ModelsPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Ativo", "Nome", "Parâmetros", "Quantização", "Tamanho", "Licença"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        sel = QPushButton("Selecionar")
        sel.clicked.connect(self.select)
        ver = QPushButton("Verificar integridade")
        ver.clicked.connect(self.verify)
        imp = QPushButton("Importar…")
        imp.setEnabled(False)
        imp.setToolTip("Nesta versão use: orakion models import (F2: assistente gráfico)")
        bar = QHBoxLayout()
        bar.addWidget(imp)
        bar.addStretch(1)
        bar.addWidget(ver)
        bar.addWidget(sel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("Modelos")
        title.setObjectName("brand")
        lay.addWidget(title)
        lay.addWidget(self.table, 1)
        lay.addLayout(bar)
        self.refresh()

    def refresh(self):
        rows = self.win.ctx.catalog.list()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            mf = r["manifest"]
            vals = ["●" if r["selected"] else "", mf["name"], mf.get("parameters") or "", mf.get("quantization") or "",
                    f"{r['size_bytes'] / 1024**3:.2f} GiB", mf["license"]]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.ItemDataRole.UserRole, r["id"])
                self.table.setItem(i, j, it)

    def _current(self):
        it = self.table.item(self.table.currentRow(), 0)
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def select(self):
        mid = self._current()
        if mid:
            try:
                self.win.ctx.catalog.select(mid)
            except OrakionError as e:
                QMessageBox.warning(self, "Modelos", e.message)
            self.refresh()
            self.win.update_status()

    def verify(self):
        mid = self._current()
        if mid:
            r = self.win.ctx.catalog.verify(mid)
            QMessageBox.information(self, "Integridade", "SHA-256 confere." if r["ok"] else
                                    f"Falha de integridade: status {r['status']}.")
            self.refresh()


class InfraPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.view = QTextBrowser()
        btn = QPushButton("Atualizar diagnóstico")
        btn.clicked.connect(self.refresh)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("Infraestrutura")
        title.setObjectName("brand")
        lay.addWidget(title)
        lay.addWidget(self.view, 1)
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignRight)

    def refresh(self):
        from orakion.hardware.detect import detect
        from orakion.hardware.profiles import propose_profile
        from orakion.health.check import run_checks

        hw = detect(self.win.ctx.config.home)
        prof = propose_profile(hw)
        rep = run_checks(self.win.ctx)
        lines = ["### Hardware", "",
                 f"- **CPU:** {hw.cpu_model} — {hw.cpu_physical_cores} núcleos ({', '.join(hw.cpu_flags)})",
                 f"- **RAM:** {hw.ram_total_gib} GiB (disponível {hw.ram_available_gib} GiB)",
                 f"- **GPU:** {', '.join(f'{g.vendor} {g.name}' for g in hw.gpus) or 'nenhuma detectada'}",
                 f"- **Disco livre:** {hw.disk_free_gib} GiB",
                 f"- **Perfil proposto:** {prof.name} — {prof.recommended_params_b}", "", "### Saúde", ""]
        lines += [f"- **{c['status'].upper()}** {c['name']}: {c['detail']}" for c in rep["checks"]]
        if hw.not_verified:
            lines += ["", "### Não verificado", ""] + [f"- {n}" for n in hw.not_verified]
        doc = QTextDocument()
        doc.setMarkdown("\n".join(lines), QTextDocument.MarkdownFeature.MarkdownNoHTML)
        self.view.setDocument(doc)

    def showEvent(self, e):  # noqa: N802 - API Qt
        self.refresh()
        super().showEvent(e)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{PRODUCT_NAME} — ORAKION COMMAND")
        self.resize(1280, 800)

        side = QWidget()
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("ORAKION")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setToolTip("Marcador provisório: logo oficial ainda não recebido")
        brand.setStyleSheet(f"background: {PANEL}; padding: 18px 0 2px 0;")
        sub = QLabel("logo provisório")
        sub.setObjectName("muted")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet(f"background: {PANEL}; font-size: 10px; padding-bottom: 12px;")
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setAccessibleName("Navegação")
        self._nav_keys: list[str | None] = []
        for label, key, phase in NAV_ITEMS:
            it = QListWidgetItem(label if key else f"{label}  ·  Planejado")
            if not key:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                it.setToolTip(f"Planejado para a fase {phase}. Não disponível nesta versão.")
            self.nav.addItem(it)
            self._nav_keys.append(key)
        self.nav.currentRowChanged.connect(self._on_nav)
        sl.addWidget(brand)
        sl.addWidget(sub)
        sl.addWidget(self.nav, 1)

        self.stack = QStackedWidget()
        self.chat_page = ChatPage(self)
        self.history_page = HistoryPage(self)
        self.models_page = ModelsPage(self)
        self.infra_page = InfraPage(self)
        self.pages = {"chat": self.chat_page, "history": self.history_page, "models": self.models_page,
                      "infra": self.infra_page}
        for p in self.pages.values():
            self.stack.addWidget(p)

        central = QWidget()
        cl = QHBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(side)
        cl.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.st_core = QLabel()
        self.st_model = QLabel()
        self.st_net = QLabel()
        self.st_tps = QLabel()
        self.st_ver = QLabel(f"v{__version__}")
        for w in (self.st_core, self.st_model, self.st_net, self.st_tps):
            self.statusBar().addWidget(w)
        self.statusBar().addPermanentWidget(self.st_ver)
        new_sc = QAction(self)
        new_sc.setShortcut(QKeySequence("Ctrl+N"))
        new_sc.triggered.connect(lambda: self.show_page("chat", new=True))
        self.addAction(new_sc)
        self.nav.setCurrentRow(0)
        self.update_status()

    def _on_nav(self, row: int):
        key = self._nav_keys[row] if 0 <= row < len(self._nav_keys) else None
        if key == "chat":
            self.chat_page.new_session()
        if key:
            self.stack.setCurrentWidget(self.pages[key])
            if key == "history":
                self.history_page.refresh()
            if key == "models":
                self.models_page.refresh()

    def show_page(self, key: str, new: bool = False):
        if new:
            self.chat_page.new_session()
        self.stack.setCurrentWidget(self.pages[key])

    def update_status(self, tps: float | None = None):
        from orakion.guardian.network import offline_status

        eng = self.ctx.engine.health()
        self.st_core.setText("Núcleo: ativo" if eng.get("engine") != "indisponível" else "Núcleo: motor ausente")
        try:
            m = self.ctx.catalog.selected()
            res = eng.get("resident") or []
            names = {x.sha256: x.name for x in self.ctx.catalog.ready_models()}
            loaded = ", ".join(names.get(r["sha256"], "?") for r in res) or "nenhum carregado"
            n_ready = len(names)
            self.st_model.setText(f"Modelos: {n_ready} prontos · residentes: {loaded}")
            self.st_model.setToolTip(f"Selecionado (roteamento manual): {m.name}")
        except OrakionError:
            self.st_model.setText("Modelo: nenhum")
        self.st_net.setText(offline_status()["label"])
        if tps:
            self.st_tps.setText(f"{tps} tok/s")

    def closeEvent(self, e):  # noqa: N802 - API Qt
        if self.chat_page.token:
            self.chat_page.token.cancel("app_closing")
        if self.chat_page.thread:
            self.chat_page.thread.quit()
            self.chat_page.thread.wait(5000)
        self.ctx.close()
        super().closeEvent(e)


def main(home: str | None = None, argv: list[str] | None = None) -> int:
    from orakion.app import create_app_context

    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName(PRODUCT_NAME)
    app.setStyleSheet(STYLE)
    try:
        ctx = create_app_context(Path(home) if home else None)
    except OrakionError as e:
        QMessageBox.critical(None, PRODUCT_NAME, e.message)
        return 1
    win = MainWindow(ctx)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
