"""ORAKION COMMAND — aplicativo desktop nativo (PySide6).

Chat com streaming e cancelamento, histórico pesquisável, memória, documentos locais, modelos, infraestrutura,
configurações e o ORAK (guia visual contextual ligado aos estados reais do Core — ver command/orak/).
Itens do menu ainda não implementados aparecem desabilitados como "Planejado" (nunca simulados).
Logo oficial ainda não recebido: usa marcador provisório identificado (ver assets/branding/README.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QKeySequence, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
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
    QSlider,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from orakion import PRODUCT_NAME, __version__
from orakion.command import brand, theme
from orakion.command.orak.help import suggestion_for_error
from orakion.command.orak.panel import HighlightOverlay, OrakHelpPanel
from orakion.command.orak.state import OrakStateMachine
from orakion.command.orak.widget import OrakWidget
from orakion.command.settings import UiSettings
from orakion.core.modes import MODES
from orakion.errors import OrakionError
from orakion.inference.base import CancelToken
from orakion.storage.db import LOCAL_USER_ID
from orakion.util import to_local_display

NAVY, PANEL, BORDER, TEXT, MUTED, ACCENT = theme.NAVY, theme.PANEL, theme.BORDER, theme.TEXT, theme.MUTED, theme.ACCENT

STYLE = f"""
QWidget {{ background: {NAVY}; color: {TEXT}; font-size: 14px; }}
QListWidget#nav {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding: 6px; }}
QListWidget#nav::item {{ padding: 9px 12px; border-radius: 6px; }}
QListWidget#nav::item:selected {{ background: {theme.SELECT}; color: {TEXT}; border-left: 2px solid {ACCENT}; }}
QListWidget#nav::item:disabled {{ color: #4A5874; }}
QTextBrowser, QPlainTextEdit, QLineEdit, QTableWidget, QListWidget {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px;
    selection-background-color: #24407A; }}
QPlainTextEdit#input {{ border: 1px solid #2A3B5C; background: {theme.PANEL_2}; }}
QPlainTextEdit#input:focus {{ border: 1px solid #4A6290; }}
QPushButton {{ background: {theme.SELECT}; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 16px; }}
QPushButton:hover {{ background: #22375F; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: {theme.ACCENT_HOVER}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {theme.IVORY}; }}
QPushButton:disabled {{ color: #4A5874; background: {PANEL}; }}
QComboBox {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 10px; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; padding: 6px; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#brand {{ font-size: 18px; font-weight: 600; letter-spacing: 3px; }}
"""

NAV_ITEMS = [
    ("Nova Sessão", "chat", None), ("Inteligência", None, "F4"), ("Histórico", "history", None),
    ("Projetos", None, "F6"), ("Conhecimento", "knowledge", None), ("Memória", "memory", None),
    ("Agentes", None, "F4"), ("Automações", None, "F6"), ("Criação", None, "F5"), ("Modelos", "models", None),
    ("Laboratório", None, "F9"), ("Infraestrutura", "infra", None), ("Configurações", "settings", None),
]


class OrakSlot(QWidget):
    """Espaço reservado no canto inferior direito de cada página: o ORAK é reposicionado aqui ao trocar de página,
    de modo que o layout garante que ele nunca cubra mensagens, campo de digitação ou controles."""

    def __init__(self):
        super().__init__()
        self.setObjectName("orak_slot")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 0, 0, 0)
        lay.setSpacing(0)

    @classmethod
    def attach(cls, page: QWidget) -> OrakSlot:
        page.orak_slot = cls()
        return page.orak_slot

    def hold(self, w: QWidget | None) -> None:
        lay = self.layout()
        if w is not None:
            lay.addWidget(w, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
            self.setFixedSize(w.width() + 6, w.height())
            self.show()
        else:
            self.setFixedSize(0, 0)
            self.hide()


def slot_row(page: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(OrakSlot.attach(page), 0, Qt.AlignmentFlag.AlignBottom)
    return row


class ChatWorker(QObject):
    event = Signal(dict)
    finished = Signal()

    def __init__(self, ctx, text, session_id, mode, token):
        super().__init__()
        self.ctx, self.text, self.session_id, self.mode, self.token = ctx, text, session_id, mode, token

    def run(self):
        task_id = None
        try:
            for ev in self.ctx.chat.chat(self.text, session_id=self.session_id, mode=self.mode, cancel=self.token):
                task_id = ev.get("task_id") or task_id
                if task_id and "task_id" not in ev:
                    ev = {**ev, "task_id": task_id}  # permite ao ORAK descartar eventos atrasados de outra tarefa
                self.event.emit(ev)
        except OrakionError as e:
            self.event.emit({"type": "error", "code": e.code, "message": e.message, "task_id": task_id})
        except Exception as e:  # noqa: BLE001
            self.event.emit({"type": "error", "code": "ORK_INTERNAL", "message": f"{type(e).__name__}: {e}",
                             "task_id": task_id})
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
        self.input.setObjectName("input")
        self.input.setAccessibleName("Mensagem")
        self.mode = QComboBox()
        for key, m in MODES.items():
            self.mode.addItem(m.label if m.implemented else f"{m.label} (Planejado)", key)
            if not m.implemented:
                self.mode.model().item(self.mode.count() - 1).setEnabled(False)
        self.mode.setCurrentIndex(list(MODES).index(win.ctx.config.default_mode))
        self.mode.setAccessibleName("Modo cognitivo")
        self.mode.setObjectName("mode")
        self.attach = QPushButton("Anexos")
        self.attach.setEnabled(False)
        self.attach.setToolTip("Planejado (F2/F3)")
        self.voice = QPushButton("Voz")
        self.voice.setEnabled(False)
        self.voice.setToolTip("Planejado (F5)")
        self.send_btn = QPushButton("Enviar")
        self.send_btn.setObjectName("primary")
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setObjectName("cancel")
        self.cancel_btn.setEnabled(False)
        self.send_btn.clicked.connect(self.send)
        self.cancel_btn.clicked.connect(self.cancel)
        self.meta = QLabel("")
        self.meta.setObjectName("meta")
        self.meta.setStyleSheet(f"color: {MUTED};")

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
        bottom = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self.input)
        left.addLayout(bar)
        bottom.addLayout(left, 1)
        self.orak_slot = OrakSlot()
        bottom.addWidget(self.orak_slot, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bottom)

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
        for sc in (send_sc, cancel_sc):  # só com foco na conversa: Esc no painel do ORAK não fica ambíguo
            sc.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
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
            # Tela inicial: marca d'água com o símbolo oficial (logo fornecido pelo proprietário), em baixa opacidade
            dpr = self.view.devicePixelRatioF()
            self.view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("brand:simbolo"),
                                             brand.pixmap(brand.SYMBOL, 150, dpr=dpr, opacity=0.09))
            self.view.setHtml(
                "<br>" * 5 + "<div style='text-align:center;'>"
                "<p><img src='brand:simbolo' width='150' height='150'></p>"
                f"<p style='font-size:15px; color:{theme.IVORY}; letter-spacing:3px;'>{PRODUCT_NAME.upper()}</p>"
                f"<p style='color:{MUTED};'>Inteligência local e offline. Nada sai deste computador.</p>"
                f"<p style='color:{MUTED};'>Escreva abaixo e pressione Ctrl+Enter. "
                f"Clique no ORAK para ajuda sobre esta tela.</p></div>")
            return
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
        self.win.orak_machine.on_core_event(ev)
        t = ev["type"]
        if t == "error":
            self.win.offer_suggestion(ev.get("code"))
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
        self.search.setObjectName("history_search")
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
        lay.addLayout(slot_row(self))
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
        self.table.setObjectName("models_table")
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
        bar.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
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
            if not r["ok"]:
                self.win.orak_machine.warn("Falha de integridade do modelo")
            QMessageBox.information(self, "Integridade", "SHA-256 confere." if r["ok"] else
                                    f"Falha de integridade: status {r['status']}.")
            self.refresh()


class InfraPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.view = QTextBrowser()
        btn = QPushButton("Atualizar diagnóstico")
        btn.setObjectName("infra_refresh")
        btn.clicked.connect(self.refresh)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        title = QLabel("Infraestrutura")
        title.setObjectName("brand")
        lay.addWidget(title)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(row)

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


class MemoryPage(QWidget):
    """Memória persistente explícita (mesma MemoryStore da CLI/API)."""

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        title = QLabel("Memória")
        title.setObjectName("brand")
        info = QLabel("Somente o que você pedir é memorizado. Senhas e chaves são recusadas. Esquecer apaga o "
                      "conteúdo de verdade.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        self.input = QLineEdit()
        self.input.setObjectName("memory_input")
        self.input.setPlaceholderText("Ex.: Prefiro respostas objetivas, em tópicos.")
        self.input.setAccessibleName("Nova memória")
        self.kind = QComboBox()
        for key, label in (("preference", "Preferência"), ("instruction", "Instrução"), ("fact", "Fato"),
                           ("note", "Nota")):
            self.kind.addItem(label, key)
        add = QPushButton("Memorizar")
        add.setObjectName("primary")
        add.clicked.connect(self.add)
        self.input.returnPressed.connect(self.add)
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(self.kind)
        row.addWidget(add)
        self.list = QListWidget()
        self.list.setAccessibleName("Memórias")
        forget = QPushButton("Esquecer selecionada")
        forget.clicked.connect(self.forget)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(info)
        lay.addLayout(row)
        lay.addWidget(self.list, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(forget, 0, Qt.AlignmentFlag.AlignBottom)
        bottom.addStretch(1)
        bottom.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bottom)

    def refresh(self):
        self.list.clear()
        names = {"fact": "fato", "preference": "preferência", "instruction": "instrução", "note": "nota"}
        for m in self.win.ctx.memory.list(LOCAL_USER_ID):
            it = QListWidgetItem(f"[{names.get(m['kind'], m['kind'])}] {m['content']}")
            it.setData(Qt.ItemDataRole.UserRole, m["id"])
            self.list.addItem(it)

    def add(self):
        text = self.input.text().strip()
        if not text:
            return
        try:
            self.win.ctx.memory.remember(LOCAL_USER_ID, text, kind=self.kind.currentData())
        except OrakionError as e:
            self.win.orak_machine.warn(e.message)
            QMessageBox.warning(self, "Memória", e.message)
            return
        self.input.clear()
        self.refresh()

    def forget(self):
        it = self.list.currentItem()
        if it and QMessageBox.question(self, "Memória", "Esquecer esta memória? O conteúdo será apagado.") \
                == QMessageBox.StandardButton.Yes:
            self.win.ctx.memory.forget(it.data(Qt.ItemDataRole.UserRole), LOCAL_USER_ID)
            self.refresh()

    def showEvent(self, e):  # noqa: N802
        self.refresh()
        super().showEvent(e)


class KnowledgePage(QWidget):
    """Base documental local (texto/Markdown) com busca e citações."""

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        title = QLabel("Conhecimento")
        title.setObjectName("brand")
        info = QLabel("Documentos de texto e Markdown deste computador. Nas conversas, trechos relevantes viram "
                      "fontes citadas como [D1]. PDF e Word: Planejado.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        add = QPushButton("Adicionar documentos…")
        add.setObjectName("knowledge_add")
        add.clicked.connect(self.add)
        remove = QPushButton("Remover selecionado")
        remove.clicked.connect(self.remove)
        self.list = QListWidget()
        self.list.setAccessibleName("Documentos")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Testar busca nos documentos…")
        self.search.returnPressed.connect(self.run_search)
        self.results = QTextBrowser()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(info)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.search)
        lay.addWidget(self.results, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(add, 0, Qt.AlignmentFlag.AlignBottom)
        bottom.addWidget(remove, 0, Qt.AlignmentFlag.AlignBottom)
        bottom.addStretch(1)
        bottom.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bottom)

    def refresh(self):
        self.list.clear()
        for d in self.win.ctx.knowledge.list(LOCAL_USER_ID):
            it = QListWidgetItem(f"{d['title']}  ·  {d['chunk_count']} fragmentos")
            it.setData(Qt.ItemDataRole.UserRole, d["id"])
            self.list.addItem(it)

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Adicionar documentos", str(Path.home()),
                                                "Texto (*.txt *.md *.markdown *.rst *.csv *.log *.json *.py)")
        for p in paths:
            try:
                self.win.ctx.knowledge.ingest_file(LOCAL_USER_ID, p)
            except OrakionError as e:
                self.win.orak_machine.warn(e.message)
                QMessageBox.warning(self, "Conhecimento", f"{Path(p).name}: {e.message}")
        self.refresh()

    def remove(self):
        it = self.list.currentItem()
        if it:
            self.win.ctx.knowledge.remove(it.data(Qt.ItemDataRole.UserRole), LOCAL_USER_ID)
            self.refresh()

    def run_search(self):
        hits = self.win.ctx.knowledge.retrieve(LOCAL_USER_ID, self.search.text())
        md = "\n\n".join(f"**[{h.label}] {h.title}" + (f" › {h.heading}" if h.heading else "") + f"**\n\n{h.content}"
                          for h in hits) or "_Nenhum trecho relevante._"
        doc = QTextDocument()
        doc.setMarkdown(md, QTextDocument.MarkdownFeature.MarkdownNoHTML)
        self.results.setDocument(doc)

    def showEvent(self, e):  # noqa: N802
        self.refresh()
        super().showEvent(e)


class SettingsPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        st = win.ui
        title = QLabel("Configurações")
        title.setObjectName("brand")
        box = QGroupBox("ORAK — guia visual")
        box.setObjectName("settings_orak")
        self.enabled = QCheckBox("Exibir o ORAK")
        self.enabled.setChecked(st.orak_enabled)
        self.collapsed = QCheckBox("Recolher (somente a cabeça)")
        self.collapsed.setChecked(st.orak_collapsed)
        self.reduced = QCheckBox("Movimento reduzido (sem flutuação, piscadas e efeitos)")
        self.reduced.setChecked(st.orak_reduced_motion)
        self.muted = QCheckBox("Silenciar sugestões")
        self.muted.setChecked(st.orak_suggestions_muted)
        self.size = QSlider(Qt.Orientation.Horizontal)
        self.size.setRange(64, 112)
        self.size.setSingleStep(4)
        self.size.setValue(st.orak_height)
        self.size.setAccessibleName("Tamanho do ORAK em pixels")
        self.size_lbl = QLabel(f"Tamanho: {st.orak_height} px")
        bl = QVBoxLayout(box)
        for w in (self.enabled, self.collapsed, self.reduced, self.muted, self.size_lbl, self.size):
            bl.addWidget(w)
        note = QLabel("O ORAK acompanha o cursor somente dentro desta janela, usando eventos da própria interface. "
                      "Nenhuma posição do cursor é gravada ou transmitida.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        bl.addWidget(note)
        self.enabled.toggled.connect(lambda v: win.apply_ui(orak_enabled=v))
        self.collapsed.toggled.connect(lambda v: win.apply_ui(orak_collapsed=v))
        self.reduced.toggled.connect(lambda v: win.apply_ui(orak_reduced_motion=v))
        self.muted.toggled.connect(lambda v: win.apply_ui(orak_suggestions_muted=v))
        self.size.valueChanged.connect(self._size)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(box)
        lay.addStretch(1)
        lay.addLayout(slot_row(self))

    def _size(self, v: int):
        self.size_lbl.setText(f"Tamanho: {v} px")
        self.win.apply_ui(orak_height=v)

    def sync(self):
        st = self.win.ui
        for cb, v in ((self.enabled, st.orak_enabled), (self.collapsed, st.orak_collapsed),
                      (self.reduced, st.orak_reduced_motion), (self.muted, st.orak_suggestions_muted)):
            cb.blockSignals(True)
            cb.setChecked(v)
            cb.blockSignals(False)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{PRODUCT_NAME} — ORAKION COMMAND")
        self.setWindowIcon(brand.app_icon())
        self.resize(1280, 800)
        self._ui_path = ctx.config.home / "ui.json"
        self.ui = UiSettings.load(self._ui_path)
        self.orak_machine = OrakStateMachine()

        side = QWidget()
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        logo_box = QWidget()
        logo_box.setStyleSheet(f"background: {PANEL};")
        lb = QVBoxLayout(logo_box)
        lb.setContentsMargins(0, 18, 0, 14)
        logo = brand.LogoWidget(brand.LOGO, max_width=118)
        logo.setObjectName("brand_logo")
        logo.setToolTip("ORAKION — logo oficial")
        lb.addWidget(logo)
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
        sl.addWidget(logo_box)
        sl.addWidget(self.nav, 1)

        self.stack = QStackedWidget()
        self.chat_page = ChatPage(self)
        self.history_page = HistoryPage(self)
        self.models_page = ModelsPage(self)
        self.infra_page = InfraPage(self)
        self.memory_page = MemoryPage(self)
        self.knowledge_page = KnowledgePage(self)
        self.settings_page = SettingsPage(self)
        self.pages = {"chat": self.chat_page, "history": self.history_page, "models": self.models_page,
                      "infra": self.infra_page, "memory": self.memory_page, "knowledge": self.knowledge_page,
                      "settings": self.settings_page}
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
        self.st_net.setObjectName("status_net")
        self.st_tps = QLabel()
        self.st_ver = QLabel(f"v{__version__}")
        for w in (self.st_core, self.st_model, self.st_net, self.st_tps):
            self.statusBar().addWidget(w)
        self.statusBar().addPermanentWidget(self.st_ver)
        new_sc = QAction(self)
        new_sc.setShortcut(QKeySequence("Ctrl+N"))
        new_sc.triggered.connect(lambda: self.show_page("chat", new=True))
        self.addAction(new_sc)
        self.orak = OrakWidget(self.orak_machine, height=self.ui.orak_height,
                               reduced_motion=self.ui.orak_reduced_motion, collapsed=self.ui.orak_collapsed)
        self.orak.suggestions_muted = self.ui.orak_suggestions_muted
        self.orak.help_requested.connect(self.open_help)
        self.orak.settings_changed.connect(lambda d: self.apply_ui(**d))
        self.help_panel = OrakHelpPanel(central)
        self.help_panel.reduced_motion = self.ui.orak_reduced_motion
        self.help_panel.show_target.connect(self.highlight)
        self.help_panel.navigate.connect(self._help_navigate)
        self.help_panel.mute_changed.connect(lambda v: self.apply_ui(orak_suggestions_muted=v))
        self.help_panel.closed.connect(lambda: self.orak_machine.set_guiding(False))
        self.overlay = HighlightOverlay(central)
        self._pending_topic: str | None = None
        self.stack.currentChanged.connect(lambda _i: self._place_orak())
        self.nav.setCurrentRow(0)
        self._place_orak()
        self.update_status()

    # ------------------------------------------------------------------ ORAK
    def current_page_key(self) -> str:
        w = self.stack.currentWidget()
        return next((k for k, p in self.pages.items() if p is w), "chat")

    def _place_orak(self) -> None:
        page = self.stack.currentWidget()
        for p in self.pages.values():
            if p is not page and getattr(p, "orak_slot", None):
                p.orak_slot.hold(None)
        slot = getattr(page, "orak_slot", None)
        if slot is None:
            return
        if self.ui.orak_enabled:
            slot.hold(self.orak)
            self.orak.show()
        else:
            self.orak.hide()
            slot.hold(None)

    def apply_ui(self, **kw) -> None:
        self.ui.update(**kw)
        self.ui.save(self._ui_path)
        if "orak_height" in kw:
            self.orak.set_height(self.ui.orak_height)
        if "orak_collapsed" in kw and self.orak.collapsed != self.ui.orak_collapsed:
            self.orak.collapsed = self.ui.orak_collapsed
            self.orak.set_height(self.ui.orak_height)
        if "orak_reduced_motion" in kw:
            self.orak.reduced_motion = self.ui.orak_reduced_motion
            self.help_panel.reduced_motion = self.ui.orak_reduced_motion
            self.orak.update()
        self.orak.suggestions_muted = self.ui.orak_suggestions_muted
        self.orak_machine.set_disabled(not self.ui.orak_enabled)
        if not self.ui.orak_enabled:
            self.help_panel.close_panel()
        self.settings_page.sync()
        self._place_orak()

    def offer_suggestion(self, code: str | None) -> None:
        topic = suggestion_for_error(code)
        if topic and not self.ui.orak_suggestions_muted:
            self._pending_topic = topic.id
            self.orak.set_suggestion(topic.title)

    def open_help(self) -> None:
        if self.help_panel.isVisible():
            self.help_panel.close_panel()
            return
        self.orak_machine.set_guiding(True)
        self.help_panel.open_for(self.current_page_key(), self.orak, focus_topic=self._pending_topic,
                                 muted=self.ui.orak_suggestions_muted)
        self._pending_topic = None
        self.orak.set_suggestion(None)
        hp = self.help_panel
        self.orak.point_at(QPointF(hp.mapToGlobal(hp.rect().center())))  # gesto na direção do painel

    def _help_navigate(self, key: str) -> None:
        if key in self.pages:
            self.nav.setCurrentRow(next(i for i, k in enumerate(self._nav_keys) if k == key))

    def highlight(self, object_name: str) -> None:
        target = self.findChild(QWidget, object_name)
        if target is None or not target.isVisible():
            return
        self.overlay.show_for(target)
        self.help_panel.raise_()
        self.orak.point_at(QPointF(target.mapToGlobal(target.rect().center())))  # aponta o controle destacado

    # ------------------------------------------------------------------ navegação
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
            if key == "settings":
                self.settings_page.sync()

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

    argv = list(argv or sys.argv)
    shot = None
    if "--screenshot" in argv:  # verificação automatizada: abre, captura a janela real e sai
        i = argv.index("--screenshot")
        shot = argv[i + 1] if i + 1 < len(argv) else "orakion.png"
        del argv[i:i + 2]
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(PRODUCT_NAME)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(brand.app_icon())
    try:
        ctx = create_app_context(Path(home) if home else None)
    except OrakionError as e:
        QMessageBox.critical(None, PRODUCT_NAME, e.message)
        return 1
    win = MainWindow(ctx)
    win.show()
    if shot:
        from PySide6.QtCore import QTimer

        def grab():
            win.grab().save(shot)
            app.quit()

        QTimer.singleShot(2500, grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
