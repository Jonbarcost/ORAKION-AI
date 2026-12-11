"""ORAKION COMMAND — aplicativo desktop nativo (PySide6).

Chat com streaming e cancelamento, histórico pesquisável, memória, documentos locais, modelos, infraestrutura,
configurações e o ORAK (guia visual contextual ligado aos estados reais do Core — ver command/orak/).
Itens do menu ainda não implementados aparecem desabilitados como "Planejado" (nunca simulados).
Logo oficial ainda não recebido: usa marcador provisório identificado (ver assets/branding/README.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QPen, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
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
    QSizePolicy,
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
from orakion.command.render import conversation_html
from orakion.command.settings import UiSettings
from orakion.core.modes import MODES
from orakion.errors import OrakionError
from orakion.inference.base import CancelToken
from orakion.memory.store import MEMORY_TYPES, TYPE_LABEL
from orakion.storage.db import LOCAL_USER_ID
from orakion.util import to_local_display, utc_now

NAVY, PANEL, BORDER, TEXT, MUTED, ACCENT = theme.NAVY, theme.PANEL, theme.BORDER, theme.TEXT, theme.MUTED, theme.ACCENT

STYLE = f"""
QWidget {{ background: {NAVY}; color: {TEXT}; font-size: 14px; }}
QListWidget#nav {{ background: {PANEL}; border: none; border-right: 1px solid {BORDER}; padding: 6px; }}
QListWidget#nav::item {{ padding: 9px 12px; border-radius: 6px; }}
QListWidget#nav::item:selected {{ background: {theme.SELECT}; color: {TEXT}; border-left: 2px solid {ACCENT}; }}
QListWidget#nav::item:disabled {{ color: #3E4C66; }}
QTextBrowser, QPlainTextEdit, QLineEdit, QTableWidget, QListWidget {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 8px;
    selection-background-color: #24407A; }}
QTextBrowser#chatView {{ background: transparent; border: none; padding: 0 8px; }}
QFrame#composer {{ background: {theme.PANEL_2}; border: 1px solid #253656; border-radius: 16px; }}
QFrame#composer QLabel, QFrame#composer QWidget#composer_bar {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; border: none; }}
QScrollBar::handle:vertical {{ background: #2A3A5C; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3A4E74; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QPlainTextEdit#input {{ border: none; background: transparent; padding: 4px 2px; font-size: 14px; }}
QFrame#composer QComboBox {{ background: transparent; border: 1px solid transparent; border-radius: 12px;
    padding: 3px 8px; color: {MUTED}; font-size: 12px; }}
QFrame#composer QComboBox:hover {{ border: 1px solid {BORDER}; color: {TEXT}; }}
QFrame#composer QPushButton {{ border-radius: 14px; padding: 5px 14px; font-size: 13px; }}
QFrame#composer QPushButton#attach {{ background: transparent; border: 1px solid {BORDER}; color: {MUTED};
    font-size: 15px; min-width: 28px; max-width: 28px; padding: 0px; border-radius: 15px; }}
QFrame#composer QPushButton#attach:hover {{ color: {TEXT}; border-color: #3A4E74; }}
QPushButton#chat_export {{ background: transparent; border: none; color: {MUTED}; font-size: 12px; padding: 4px 8px; }}
QPushButton#chat_export:hover {{ color: {TEXT}; }}
QLineEdit#chat_find {{ max-width: 260px; padding: 4px 8px; border-radius: 12px; font-size: 12px; }}
QPushButton {{ background: {theme.SELECT}; border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 16px; }}
QPushButton:hover {{ background: #22375F; }}
QPushButton#primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: {theme.ACCENT_HOVER}; border-color: {theme.ACCENT_HOVER}; }}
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


class Job(QObject):
    """Executa uma função fora da thread da interface (ingestão de anexos, primeira execução)."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except OrakionError as e:
            self.failed.emit(e.message)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}")


def run_job(owner: QObject, fn, on_done, on_failed=None, on_progress=None) -> QThread:
    th = QThread(owner)
    job = Job(fn)
    job.moveToThread(th)
    th.started.connect(job.run)
    job.done.connect(on_done)
    if on_failed:
        job.failed.connect(on_failed)
    if on_progress:
        job.progress.connect(on_progress)
    job.done.connect(th.quit)
    job.failed.connect(th.quit)
    th.finished.connect(job.deleteLater)
    th._job = job  # mantém a referência viva
    th.start()
    return th


def topology_paint(p: QPainter, w: int, h: int, alpha: int = 12) -> None:
    """Fundo discreto de topologia de rede (determinístico, sem animação, custo de um único desenho)."""
    import random

    rnd = random.Random(7)  # noqa: S311 - só posição de pontos decorativos
    cols, rows = max(4, w // 150), max(3, h // 140)
    pts = [QPointF((c + 0.5 + rnd.uniform(-0.35, 0.35)) * w / cols, (r + 0.5 + rnd.uniform(-0.35, 0.35)) * h / rows)
           for r in range(rows) for c in range(cols)]
    line = QColor(theme.IVORY)
    line.setAlpha(alpha)
    p.setPen(QPen(line, 1))
    for a in range(len(pts)):
        for b in range(a + 1, len(pts)):
            d = (pts[a] - pts[b]).manhattanLength()
            if d < 1.25 * max(w / cols, h / rows) and rnd.random() < 0.55:
                p.drawLine(pts[a], pts[b])
    dot = QColor(theme.IVORY)
    dot.setAlpha(alpha * 2)
    p.setPen(Qt.PenStyle.NoPen)
    for k, pt in enumerate(pts):
        c = QColor(theme.ACCENT) if k % 11 == 3 else dot
        if k % 11 == 3:
            c.setAlpha(alpha * 3)
        p.setBrush(c)
        p.drawEllipse(pt, 2.2, 2.2)


class ChatPage(QWidget):
    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.session_id: str | None = None
        self.messages: list[dict] = []
        self.token: CancelToken | None = None
        self.thread: QThread | None = None
        self._codes: list[str] = []
        self._attachments: list[str] = []

        self.view = QTextBrowser()
        self.view.setObjectName("chatView")
        self.view.setOpenLinks(False)
        self.view.setOpenExternalLinks(False)
        self.view.anchorClicked.connect(self._on_anchor)
        self.view.setAccessibleName("Conversa")
        self.view.viewport().setAutoFillBackground(False)
        # barra superior discreta: busca na conversa e exportação
        self.find = QLineEdit()
        self.find.setObjectName("chat_find")
        self.find.setPlaceholderText("Buscar nesta conversa (Ctrl+F)")
        self.find.setAccessibleName("Buscar na conversa")
        self.find.setClearButtonEnabled(True)
        self.find.returnPressed.connect(self.find_next)
        self.find.hide()
        self.export_btn = QPushButton("Exportar")
        self.export_btn.setObjectName("chat_export")
        self.export_btn.setFlat(True)
        self.export_btn.setToolTip("Salvar a conversa em Markdown neste computador")
        self.export_btn.clicked.connect(self.export)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.find)
        top.addWidget(self.export_btn)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Pergunte qualquer coisa…")
        self.input.setToolTip("Enter envia · Shift+Enter quebra a linha · Esc cancela")
        self.input.setFixedHeight(76)
        self.input.setObjectName("input")
        self.input.setAccessibleName("Mensagem")
        self.input.installEventFilter(self)  # Enter envia; Shift+Enter quebra a linha
        self.mode = QComboBox()
        self.mode.setMaximumWidth(170)
        for key, m in MODES.items():
            self.mode.addItem(m.label if m.implemented else f"{m.label} (Planejado)", key)
            if not m.implemented:
                self.mode.model().item(self.mode.count() - 1).setEnabled(False)
        self.mode.setCurrentIndex(list(MODES).index(win.ctx.config.default_mode))
        self.mode.setAccessibleName("Modo cognitivo")
        self.mode.setObjectName("mode")
        self.mode.setToolTip("Modo cognitivo")
        self.model_sel = QComboBox()
        self.model_sel.setMaximumWidth(280)
        self.model_sel.setObjectName("model_select")
        self.model_sel.setAccessibleName("Modelo")
        self.model_sel.setToolTip("Automático: o roteador escolhe o modelo por tarefa e memória disponível")
        self.model_sel.activated.connect(self._model_chosen)
        self.attach = QPushButton("＋")
        self.attach.setObjectName("attach")
        self.attach.setToolTip("Anexar documentos (PDF, Word, Excel, CSV, texto, código): entram na base de "
                               "conhecimento local e são citados nas respostas")
        self.attach.setAccessibleName("Anexar documentos")
        self.attach.clicked.connect(self.add_attachments)
        self.attach.setFixedSize(30, 30)
        self.voice = QPushButton("Voz")
        self.voice.setEnabled(False)
        self.voice.setToolTip("Planejado (F5)")
        self.voice.hide()
        self.send_btn = QPushButton("Enviar")
        self.send_btn.setObjectName("primary")
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setObjectName("cancel")
        self.cancel_btn.setEnabled(False)
        self.send_btn.clicked.connect(self.send)
        self.cancel_btn.clicked.connect(self.cancel)
        self.meta = QLabel("")
        self.meta.setObjectName("meta")
        self.meta.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        # texto variável (modelo, tokens, velocidade) nunca alarga a janela: ocupa o espaço que sobrar
        self.meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.chips = QLabel("")
        self.chips.setObjectName("muted")
        self.chips.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        self.chips.hide()

        composer = QFrame()
        composer.setObjectName("composer")
        cl = QVBoxLayout(composer)
        cl.setContentsMargins(12, 8, 10, 8)
        cl.setSpacing(4)
        cl.addWidget(self.chips)
        cl.addWidget(self.input)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        for w in (self.attach, self.mode, self.model_sel):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.meta)
        bar.addWidget(self.cancel_btn)
        bar.addWidget(self.send_btn)
        cl.addLayout(bar)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 10, 20, 16)
        lay.addLayout(top)
        lay.addWidget(self.view, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(composer, 1)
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
        find_sc = QAction(self)
        find_sc.setShortcut(QKeySequence("Ctrl+F"))
        find_sc.triggered.connect(self.toggle_find)
        for sc in (send_sc, cancel_sc, find_sc):  # só com foco na conversa: Esc no painel do ORAK não fica ambíguo
            sc.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.addAction(cancel_sc)
        self.addAction(find_sc)
        self.refresh_models()
        self.render()

    # ------------------------------------------------------------------ fundo
    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(NAVY))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        topology_paint(p, self.width(), self.height())
        if not self.messages:  # marca d'água centralizada na área da conversa
            g = self.view.geometry()
            side = max(120, min(240, int(min(g.width(), g.height()) * 0.45)))
            pm = brand.pixmap(brand.SYMBOL, side, dpr=self.devicePixelRatioF(), opacity=0.07)
            p.drawPixmap(g.center().x() - side // 2, g.center().y() - side // 2, pm)

    # ------------------------------------------------------------------ modelos
    def refresh_models(self):
        ctx = self.win.ctx
        self.model_sel.blockSignals(True)
        self.model_sel.clear()
        self.model_sel.addItem("Automático", None)
        try:
            models = [m for m in ctx.catalog.ready_models()
                      if "lab_only" not in m.governance.get("restrictions", [])]
        except Exception:  # noqa: BLE001
            models = []
        for m in models:
            st = ctx.catalog.product_status(m)
            self.model_sel.addItem(m.name + ("" if st in ("homologado",) else f"  · {st}"), m.id)
        cur = None
        if ctx.chat.manual_routing:
            try:
                cur = ctx.catalog.selected().id
            except OrakionError:
                cur = None
        idx = self.model_sel.findData(cur) if cur else 0
        self.model_sel.setCurrentIndex(max(idx, 0))
        self.model_sel.blockSignals(False)

    def _model_chosen(self, _i):
        mid = self.model_sel.currentData()
        if mid is None:
            self.win.ctx.chat.manual_routing = False
        else:
            try:
                self.win.ctx.catalog.select(mid)
                self.win.ctx.chat.manual_routing = True
            except OrakionError as e:
                QMessageBox.warning(self, "Modelo", e.message)
                self.refresh_models()
        self.win.update_status()

    # ------------------------------------------------------------------ sessão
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
        self.messages = []
        for m in self.win.ctx.sessions.messages(session_id, LOCAL_USER_ID):
            mt = m.get("metrics") or {}
            self.messages.append({"role": m["role"], "content": m["content"], "status": m["status"],
                                  "citations": mt.get("citations"), "answer_mode": mt.get("answer_mode"),
                                  "incomplete": mt.get("incomplete"), "metrics": mt or None})
        self.render()

    def render(self):
        if not self.messages:
            # Tela inicial limpa: só a marca d'água (símbolo oficial em baixa opacidade), desenhada no fundo da página
            self.view.setHtml("")
            self.update()
            self.export_btn.setEnabled(False)
            return
        sb = self.view.verticalScrollBar()
        at_end = sb.value() >= sb.maximum() - 40
        keep = sb.value()
        self._codes = []
        self.view.setHtml(conversation_html(self.messages, self._codes))
        self.update()  # a marca d'água sai assim que a conversa começa
        sb.setValue(sb.maximum() if at_end else keep)
        self.export_btn.setEnabled(True)

    # ------------------------------------------------------------------ ações por mensagem
    def _on_anchor(self, url: QUrl):
        s = url.toString()
        if not s.startswith("orak:"):
            return  # links externos nunca são abertos
        _, action, arg = (s.split(":", 2) + ["", ""])[:3]
        if action == "copy" and arg.isdigit() and int(arg) < len(self.messages):
            QApplication.clipboard().setText(self.messages[int(arg)]["content"])
            self.meta.setText("Resposta copiada")
        elif action == "copycode" and arg.isdigit() and int(arg) < len(self._codes):
            QApplication.clipboard().setText(self._codes[int(arg)])
            self.meta.setText("Código copiado")
        elif action == "edit" and arg.isdigit() and int(arg) < len(self.messages) and not self.token:
            self.input.setPlainText(self.messages[int(arg)]["content"])
            self.input.setFocus()
            self.meta.setText("Edite e envie: a nova versão vira uma nova mensagem")
        elif action == "regen" and not self.token:
            self.regenerate()

    def regenerate(self):
        last_user = next((m["content"] for m in reversed(self.messages) if m["role"] == "user"), None)
        if last_user and not self.token:
            self.input.setPlainText(last_user)
            self.send()

    def toggle_find(self):
        self.find.setVisible(not self.find.isVisible())
        if self.find.isVisible():
            self.find.setFocus()
            self.find.selectAll()

    def find_next(self):
        q = self.find.text()
        if q and not self.view.find(q):
            self.view.moveCursor(QTextCursor.MoveOperation.Start)
            if not self.view.find(q):
                self.meta.setText("Nada encontrado nesta conversa")

    def export(self):
        if not self.messages:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exportar conversa", str(Path.home() / "conversa-orakion.md"),
                                              "Markdown (*.md)")
        if not path:
            return
        lines = [f"# Conversa ORAKION AI — {to_local_display(utc_now())}", ""]
        for m in self.messages:
            lines += [f"## {'Você' if m['role'] == 'user' else 'ORAKION AI'}", "", m["content"], ""]
            meta = export_metrics_line(m)
            if meta:
                lines += [meta, ""]
            if m.get("citations"):
                lines += ["Fontes: " + "; ".join(f"[{c['label']}] {c['title']}" for c in m["citations"]), ""]
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        self.meta.setText(f"Exportada: {Path(path).name}")

    # ------------------------------------------------------------------ anexos
    def add_attachments(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Anexar documentos", str(Path.home()),
            "Documentos (*.pdf *.docx *.xlsx *.csv *.tsv *.json *.md *.txt *.log *.rst *.py *.js *.ts *.sql *.yaml "
            "*.yml *.toml *.ini *.xml *.html);;Todos (*)")
        if not paths:
            return
        self.attach.setEnabled(False)
        self.meta.setText(f"Lendo {len(paths)} anexo(s)…")
        kn = self.win.ctx.knowledge

        def work(progress):
            out = []
            for p in paths:
                progress(Path(p).name)
                try:
                    d = kn.ingest_file(LOCAL_USER_ID, p)
                    out.append((Path(p).name, None, d))
                except OrakionError as e:
                    out.append((Path(p).name, e.message, None))
                except Exception as e:  # noqa: BLE001 - um anexo ruim não derruba os outros nem o programa
                    out.append((Path(p).name, f"{type(e).__name__}: {e}", None))
            return out

        def failed(msg: str):
            self.attach.setEnabled(True)
            self.meta.setText("Falha ao ler anexos")
            self.win.orak_machine.warn(msg)
            QMessageBox.warning(self, "Anexos", f"Não foi possível ler os anexos: {msg}")

        def done(res):
            self.attach.setEnabled(True)
            ok = [n for n, err, _ in res if not err]
            bad = [f"{n}: {err}" for n, err, _ in res if err]
            sem = [d.get("semantic") or {} for _, err, d in res if not err and d]
            weak = next((x.get("detail") for x in sem if x.get("status") == "falha"), None)
            if weak:
                self.win.orak_machine.warn("Anexo lido só com busca por palavras: " + weak)
            self._attachments += ok
            self.chips.setText("Anexos: " + ", ".join(self._attachments) if self._attachments else "")
            self.chips.setVisible(bool(self._attachments))
            self.meta.setText(f"{len(ok)} anexo(s) prontos" + (f", {len(bad)} com falha" if bad else ""))
            if bad:
                self.win.orak_machine.warn(bad[0])
                QMessageBox.warning(self, "Anexos", "\n".join(bad))
            self.win.knowledge_page.refresh()

        run_job(self, work, done, on_failed=failed, on_progress=lambda n: self.meta.setText(f"Lendo {n}…"))

    # ------------------------------------------------------------------ envio
    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.token:
            return
        self.input.clear()
        if self._attachments:
            self._attachments = []
            self.chips.hide()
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

    def eventFilter(self, obj, ev):  # noqa: N802 - API Qt
        if obj is self.input and ev.type() == QEvent.Type.KeyPress and is_send_key(ev.key(), ev.modifiers()):
            self.send()
            return True
        return super().eventFilter(obj, ev)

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
            if ev.get("kind") == "loading":
                last["loading"] = ev["text"]
                self.win.update_status()
                self.render()
            if ev.get("kind") == "summarized":
                last["answer_mode"] = "resumida"
                last["content"] = ""
        elif t == "memory":
            self.meta.setText({"saved": "Memorizado", "known": "Já estava na memória", "corrected": "Memória "
                               "corrigida", "pending": "Contradição: revise na página Memória",
                               "refused": "Memorização recusada"}.get(ev.get("action"), "Memória"))
            self.win.memory_page.refresh()
        elif t == "route":
            gov = ev.get("governance")
            self.meta.setText("Raciocinando…" if ev.get("thinking") else "")
            self.meta.setToolTip(f"{ev['model']}" + (f" · {gov}" if gov and gov != "homologado" else "")
                                 + f" — {ev['reason']}")
        elif t == "reasoning":
            b = ev.get("budget")
            self.meta.setText("Raciocinando…" + (f" {ev.get('tokens')}/{b} tokens" if b else ""))
        elif t == "action_proposal":
            self._on_action_proposal(ev["proposal"])
        elif t == "action_result":
            o = ev["outcome"]
            self.meta.setText({"executado": f"Comando executado (código {o.get('exit_code')})",
                               "recusado": "Comando recusado", "bloqueado": "Comando bloqueado pela política",
                               "tempo_esgotado": "Comando passou do tempo limite"}.get(o["status"], "Falha no comando"))
        elif t == "context":
            last["citations"] = ev["citations"]
        elif t == "verification":
            last["verification"] = ev["status"]
            if ev["status"] != "ok":
                self.meta.setToolTip(f"Verificação de citações: {ev['status']} (inválidas: {ev['invalid']})")
        elif t == "done":
            last["status"] = "complete" if ev["status"] == "succeeded" else ev["status"]
            mt = ev.get("metrics") or {}
            last["incomplete"] = mt.get("incomplete")
            last["answer_mode"] = mt.get("answer_mode") or last.get("answer_mode")
            last["metrics"] = mt or None
            if mt:
                self.meta.setText(f"{mt.get('tokens_per_s')} tok/s")
                self.meta.setToolTip(f"{mt.get('model_name', '')} · {mt.get('completion_tokens')} tokens · primeira "
                                     f"resposta em {mt.get('ttft_ms')} ms; total {mt.get('total_ms')} ms; "
                                     f"rota: {mt.get('route', '')}")
                self.win.update_status(tps=mt.get("tokens_per_s"))
            else:
                self.meta.setText("Cancelada")
            self.render()
        elif t == "error":
            last["status"] = "failed"
            last["content"] = last["content"] or f"Erro {ev['code']}: {ev['message']}"
            self.meta.setText(ev["code"])
            self.render()

    LEVEL_LABEL = {"leitura": "Leitura (não altera nada)", "alteracao": "Alteração reversível",
                   "profunda": "Profunda (disco, rede, sistema)", "destrutiva": "DESTRUTIVA (pode perder dados)"}

    def _on_action_proposal(self, p: dict) -> None:
        """Confirmação do proprietário para um comando proposto pelo modelo (ADR-0014)."""
        from orakion.actions.policy import TYPED_WORD

        gate = self.win.ctx.actions.gate if self.win.ctx.actions else None
        if p["decision"] in ("direto", "bloquear") or gate is None:
            self.meta.setText(f"Executando: {p['command'][:80]}" if p["decision"] == "direto" else
                              "Comando bloqueado pela política")
            return
        text = (f"O ORAKION quer executar este comando:\n\n{p['command']}\n\n"
                f"Para quê: {p.get('purpose') or '(não informado)'}\n"
                f"Risco: {self.LEVEL_LABEL.get(p['level'], p['level'])}"
                + ("\nExige administrador: o Windows vai pedir a permissão (UAC)." if p.get("admin") else "")
                + ("" if p.get("reversible") else "\nPode não ser reversível."))
        if p["decision"] == "confirmar_digitando":
            from PySide6.QtWidgets import QInputDialog

            typed, ok = QInputDialog.getText(self, "Confirmar comando",
                                             text + f"\n\nDigite {TYPED_WORD} para executar:")
            gate.resolve(p["id"], bool(ok), typed or "")
        else:
            ans = QMessageBox.question(self, "Confirmar comando", text,
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                       QMessageBox.StandardButton.No)
            gate.resolve(p["id"], ans == QMessageBox.StandardButton.Yes)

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


KIND_LABEL = {"fact": "fato", "preference": "preferência", "instruction": "instrução", "note": "nota",
              "problem": "problema", "solution": "solução", "procedure": "procedimento", "strategy": "estratégia",
              "result": "resultado", "correction": "correção", "experience": "experiência"}
SOURCE_LABEL = {"message": "conversa", "document": "documento", "import": "importação", "ai_proposed": "proposta da IA",
                "correction": "correção", "experience": "experiência"}
STATUS_LABEL = {"active": "ativa", "pending": "pendente", "rejected": "rejeitada", "superseded": "substituída",
                "outdated": "desatualizada", "forgotten": "esquecida"}


class MemoryPage(QWidget):
    """Memória permanente (M-0003): tipos, pendentes para curadoria, busca, correção, histórico, exportação."""

    STATUS = (("active", "Ativas"), ("pending", "Pendentes"), ("outdated", "Desatualizadas"),
              ("rejected", "Rejeitadas"))

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        title = QLabel("Memória")
        title.setObjectName("brand")
        info = QLabel("Só é memorizado o que você ensinar (\"lembre que…\") ou aprovar. Propostas do ORAKION ficam "
                      "pendentes até sua decisão. Senhas e chaves são recusadas; esquecer apaga de verdade.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        self.input = QLineEdit()
        self.input.setObjectName("memory_input")
        self.input.setPlaceholderText("Ensinar algo novo — ex.: Prefiro respostas objetivas, em tópicos.")
        self.input.setAccessibleName("Nova memória")
        self.kind = QComboBox()
        for key, label in (("preference", "Preferência"), ("instruction", "Instrução"), ("fact", "Fato"),
                           ("procedure", "Procedimento"), ("note", "Nota")):
            self.kind.addItem(label, key)
        add = QPushButton("Memorizar")
        add.setObjectName("primary")
        add.clicked.connect(self.add)
        self.input.returnPressed.connect(self.add)
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(self.kind)
        row.addWidget(add)
        self.status = QComboBox()
        self.status.setObjectName("memory_status")
        self.status.setAccessibleName("Situação")
        for key, label in self.STATUS:
            self.status.addItem(label, key)
        self.type = QComboBox()
        self.type.setObjectName("memory_type")
        self.type.setAccessibleName("Tipo de memória")
        self.type.addItem("Todos os tipos", None)
        for t in MEMORY_TYPES:
            self.type.addItem(TYPE_LABEL[t].capitalize(), t)
        self.find = QLineEdit()
        self.find.setObjectName("memory_search")
        self.find.setPlaceholderText("Buscar…")
        self.find.setAccessibleName("Buscar memórias")
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        for w in (self.status, self.type):
            w.currentIndexChanged.connect(self.refresh)
        self.find.textChanged.connect(self.refresh)
        filt = QHBoxLayout()
        filt.addWidget(self.status)
        filt.addWidget(self.type)
        filt.addWidget(self.find, 1)
        filt.addWidget(self.summary)
        self.list = QListWidget()
        self.list.setAccessibleName("Memórias")
        self.list.setSpacing(4)
        self.list.currentItemChanged.connect(lambda *_: self._sync_buttons())
        self.list.itemDoubleClicked.connect(lambda _it: self.edit())
        self.buttons: dict[str, QPushButton] = {}
        acts = QHBoxLayout()
        for key, label, fn in (("approve", "Aprovar", self.approve), ("reject", "Rejeitar", self.reject),
                               ("edit", "Corrigir…", self.edit), ("outdated", "Desatualizada", self.outdated),
                               ("history", "Histórico", self.show_history), ("forget", "Esquecer", self.forget)):
            b = QPushButton(label)
            b.setObjectName(f"memory_{key}")
            b.clicked.connect(fn)
            self.buttons[key] = b
            acts.addWidget(b)
        acts.addStretch(1)
        exp = QPushButton("Exportar…")
        exp.clicked.connect(self.export)
        imp = QPushButton("Importar…")
        imp.clicked.connect(self.import_)
        acts.addWidget(exp)
        acts.addWidget(imp)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(info)
        lay.addLayout(row)
        lay.addLayout(filt)
        lay.addWidget(self.list, 1)
        bottom = QHBoxLayout()
        bottom.addLayout(acts, 1)
        bottom.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bottom)

    def _current(self) -> dict | None:
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _sync_buttons(self):
        m = self._current()
        st = m["status"] if m else None
        self.buttons["approve"].setVisible(st == "pending")
        self.buttons["reject"].setVisible(st == "pending")
        for k in ("edit", "outdated"):
            self.buttons[k].setVisible(st == "active")
        for k in ("history", "forget"):
            self.buttons[k].setEnabled(m is not None)

    def refresh(self):
        mem = self.win.ctx.memory
        q = self.find.text().strip().lower()
        rows = mem.list(LOCAL_USER_ID, status=self.status.currentData(), memory_type=self.type.currentData(),
                        limit=1000)
        if q:
            rows = [m for m in rows if q in m["content"].lower() or q in (m.get("project") or "").lower()]
        self.list.clear()
        for m in rows:
            kind = KIND_LABEL.get(m["kind"], m["kind"])
            tipo = TYPE_LABEL.get(m.get("memory_type") or "", "")
            extra = []
            if m.get("project"):
                extra.append(f"projeto {m['project']}")
            if (m.get("version") or 1) > 1:
                extra.append(f"v{m['version']}")
            if m.get("verification") == "verified":
                extra.append("verificada")
            if m.get("source_type") not in (None, "user_explicit"):
                extra.append(f"origem: {SOURCE_LABEL.get(m['source_type'], m['source_type'])}")
            meta = f"  —  {' · '.join(extra)}" if extra else ""
            it = QListWidgetItem(f"{m['content']}\n{kind} · {tipo}{meta}")
            it.setData(Qt.ItemDataRole.UserRole, m)
            it.setToolTip(f"Criada {to_local_display(m['created_at'])} · confiança {m.get('confidence', 1):.0%}")
            self.list.addItem(it)
        st = mem.stats(LOCAL_USER_ID)["by_status"]
        pend = st.get("pending", 0)
        self.summary.setText(f"{st.get('active', 0)} ativas" + (f" · {pend} pendente(s)" if pend else ""))
        self._sync_buttons()

    def add(self):
        text = self.input.text().strip()
        if not text:
            return
        try:
            r = self.win.ctx.memory.teach(LOCAL_USER_ID, text, kind=self.kind.currentData())
        except OrakionError as e:
            self.win.orak_machine.warn(e.message)
            QMessageBox.warning(self, "Memória", e.message)
            return
        msg = {"known": "Isso já estava memorizado.", "corrected": "Memória anterior corrigida (nova versão).",
               "pending": "Possível contradição com uma memória existente: ficou pendente para sua decisão."}
        if r["action"] in msg:
            self.summary.setText(msg[r["action"]])
        self.input.clear()
        self.refresh()

    def _act(self, fn, *a, **kw):
        m = self._current()
        if not m:
            return
        try:
            fn(m["id"], LOCAL_USER_ID, *a, **kw)
        except OrakionError as e:
            QMessageBox.warning(self, "Memória", e.message)
        self.refresh()

    def approve(self):
        verified = QMessageBox.question(self, "Memória", "Você confirma que esta informação foi verificada?\n"
                                        "Sim: aprovada como verificada · Não: aprovada sem verificação") \
            == QMessageBox.StandardButton.Yes
        self._act(self.win.ctx.memory.approve, verified=verified)

    def reject(self):
        self._act(self.win.ctx.memory.reject)

    def outdated(self):
        self._act(self.win.ctx.memory.mark_outdated)

    def edit(self):
        m = self._current()
        if not m or m["status"] != "active":
            return
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getMultiLineText(self, "Corrigir memória",
                                                 "A versão anterior fica no histórico:", m["content"])
        if ok and text.strip() and text.strip() != m["content"]:
            self._act(self.win.ctx.memory.update, text.strip())

    def show_history(self):
        m = self._current()
        if not m:
            return
        h = self.win.ctx.memory.history(m["id"], LOCAL_USER_ID)
        lines = [f"v{x.get('version') or 1} · {STATUS_LABEL.get(x['status'], x['status'])} · "
                 f"{to_local_display(x['created_at'])}\n{x['content']}" for x in h]
        QMessageBox.information(self, "Histórico da memória", "\n\n".join(lines) or "Sem histórico.")

    def forget(self):
        m = self._current()
        if m and QMessageBox.question(self, "Memória", "Esquecer esta memória e todas as versões anteriores? O "
                                      "conteúdo será apagado.") == QMessageBox.StandardButton.Yes:
            self.win.ctx.memory.forget(m["id"], LOCAL_USER_ID)
            self.refresh()

    def export(self):
        import json

        path, _ = QFileDialog.getSaveFileName(self, "Exportar memórias", str(Path.home() / "orakion-memorias.json"),
                                              "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(self.win.ctx.memory.export(LOCAL_USER_ID), ensure_ascii=False,
                                             indent=2), encoding="utf-8")
            self.summary.setText(f"Exportado: {Path(path).name}")

    def import_(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar memórias", str(Path.home()), "JSON (*.json)")
        if not path:
            return
        try:
            r = self.win.ctx.memory.import_(LOCAL_USER_ID, Path(path).read_text(encoding="utf-8"))
        except OrakionError as e:
            QMessageBox.warning(self, "Memória", e.message)
            return
        self.summary.setText(f"Importadas: {r.get('added', 0)} · ignoradas: {r.get('skipped', 0)}")
        self.refresh()

    def showEvent(self, e):  # noqa: N802
        self.refresh()
        super().showEvent(e)


class KnowledgePage(QWidget):
    """Base documental local (PDF, Word, Excel, CSV, JSON, texto, código, logs, pastas) com busca híbrida."""

    FILTER = ("Documentos (*.pdf *.docx *.xlsx *.xlsm *.csv *.tsv *.json *.md *.markdown *.txt *.rst *.log *.py "
              "*.js *.ts *.java *.c *.cpp *.cs *.go *.rs *.sql *.sh *.ps1 *.yaml *.yml *.toml *.ini *.xml *.html);;"
              "Todos (*)")

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self._busy = False
        title = QLabel("Conhecimento")
        title.setObjectName("brand")
        info = QLabel("Documentos deste computador, lidos e indexados localmente. Nas conversas, os trechos "
                      "relevantes viram fontes citadas como [D1] com página, planilha ou seção.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        self.state = QLabel()
        self.state.setObjectName("knowledge_state")
        self.state.setWordWrap(True)
        add = QPushButton("Adicionar arquivos…")
        add.setObjectName("knowledge_add")
        add.clicked.connect(self.add)
        add_dir = QPushButton("Adicionar pasta…")
        add_dir.setObjectName("knowledge_add_dir")
        add_dir.clicked.connect(self.add_dir)
        remove = QPushButton("Remover")
        remove.clicked.connect(self.remove)
        self._add_buttons = (add, add_dir)
        self.list = QListWidget()
        self.list.setAccessibleName("Documentos")
        self.list.setSpacing(4)
        self.search = QLineEdit()
        self.search.setObjectName("knowledge_search")
        self.search.setPlaceholderText("Testar a busca nos documentos e ver as fontes…")
        self.search.returnPressed.connect(self.run_search)
        self.results = QTextBrowser()
        self.results.setObjectName("knowledge_results")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(info)
        top = QHBoxLayout()
        top.addWidget(add)
        top.addWidget(add_dir)
        top.addWidget(remove)
        top.addStretch(1)
        lay.addLayout(top)
        lay.addWidget(self.state)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.search)
        lay.addWidget(self.results, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(OrakSlot.attach(self), 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bottom)

    KIND = {"pdf": "PDF", "docx": "Word", "xlsx": "Excel", "csv": "CSV", "json": "JSON", "code": "código",
            "log": "log", "text": "texto"}

    def refresh(self):
        kn = self.win.ctx.knowledge
        self.list.clear()
        for d in kn.list(LOCAL_USER_ID):
            kind = self.KIND.get(d.get("kind") or "", d.get("kind") or "texto")
            notes = f"  ·  ⚠ {d['extract_notes']}" if d.get("extract_notes") else ""
            n = d["chunk_count"]
            it = QListWidgetItem(f"{d['title']}\n{kind} · {n} trecho{'s' if n != 1 else ''}"
                                 + (f" · {d['collection']}" if d.get("collection") else "") + notes)
            it.setData(Qt.ItemDataRole.UserRole, d["id"])
            it.setToolTip(d.get("source_path") or "")
            self.list.addItem(it)
        if not self._busy:
            st = kn.status(LOCAL_USER_ID)
            sem = (f"busca semântica ativa ({st['vectors']}/{st['chunks']} trechos com vetor)"
                   if st["semantic"] == "ativa" else "busca semântica indisponível: só busca por palavras")
            self.state.setText(f"{st['documents']} documento(s) · {sem}")

    def _ingest(self, label: str, work):
        self._busy = True
        for b in self._add_buttons:
            b.setEnabled(False)
        self.state.setText(f"{label}…")

        def done(res):
            self._busy = False
            for b in self._add_buttons:
                b.setEnabled(True)
            ok, dup, bad = res
            self.refresh()
            msg = f"Indexados: {ok}" + (f" · já existentes: {dup}" if dup else "")
            if bad:
                msg += f" · com falha: {len(bad)}"
                QMessageBox.warning(self, "Conhecimento", "\n".join(bad[:15]))
            self.state.setText(msg + " — " + self.state.text())

        def failed(msg):
            self._busy = False
            for b in self._add_buttons:
                b.setEnabled(True)
            self.refresh()
            self.win.orak_machine.warn(msg)
            QMessageBox.warning(self, "Conhecimento", msg)

        run_job(self, work, done, failed, lambda s: self.state.setText(f"{label}: {s}"))

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Adicionar documentos", str(Path.home()), self.FILTER)
        if not paths:
            return
        kn = self.win.ctx.knowledge

        def work(progress):
            ok = dup = 0
            bad = []
            for n, p in enumerate(paths, 1):
                progress(f"{Path(p).name} ({n}/{len(paths)})")
                try:
                    d = kn.ingest_file(LOCAL_USER_ID, p)
                    dup += bool(d.get("duplicate"))
                    ok += not d.get("duplicate")
                except OrakionError as e:
                    bad.append(f"{Path(p).name}: {e.message}")
            return ok, dup, bad

        self._ingest("Lendo arquivos", work)

    def add_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Adicionar pasta", str(Path.home()))
        if not path:
            return
        kn = self.win.ctx.knowledge

        def work(progress):
            r = kn.ingest_directory(LOCAL_USER_ID, path, progress=lambda f, n, t: progress(f"{f} ({n}/{t})"))
            return (len(r["indexed"]), len(r["duplicates"]), [f"{x['file']}: {x['error']}" for x in r["failed"]])

        self._ingest(f"Lendo a pasta {Path(path).name}", work)

    def remove(self):
        it = self.list.currentItem()
        if it and QMessageBox.question(self, "Conhecimento", "Remover este documento da base? O arquivo original "
                                       "não é alterado.") == QMessageBox.StandardButton.Yes:
            self.win.ctx.knowledge.remove(it.data(Qt.ItemDataRole.UserRole), LOCAL_USER_ID)
            self.refresh()

    def run_search(self):
        hits = self.win.ctx.knowledge.retrieve(LOCAL_USER_ID, self.search.text())
        method = {"hibrida": "palavras + significado", "semantica": "significado", "lexical": "palavras"}
        md = "\n\n".join(
            f"**[{h.label}] {h.title}" + (f" › {h.heading}" if h.heading else "") + "**  \n"
            + f"_encontrado por {method.get(getattr(h, 'method', ''), 'palavras')}_\n\n{h.content}"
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
        for w in (self.collapsed, self.muted, self.size_lbl, self.size):  # o ORAK fica sempre presente e ativo
            bl.addWidget(w)
        self.enabled.hide()
        self.reduced.hide()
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
        cmd_box = QGroupBox("Comandos no computador")
        cmd_box.setObjectName("settings_commands")
        from orakion.actions import policy as pol

        cur = pol.load(win.ctx.config.home)
        self.cmd_profile = QComboBox()
        self.cmd_profile.setAccessibleName("Perfil de comandos")
        for name in pol.PROFILES:
            self.cmd_profile.addItem(name)
        self.cmd_profile.setCurrentText(cur.profile if cur.profile in pol.PROFILES else pol.DEFAULT_PROFILE)
        self.cmd_enabled = QCheckBox("Permitir que o ORAKION proponha comandos")
        self.cmd_enabled.setChecked(cur.enabled)
        cmd_note = QLabel("Padrão: alterações pedem confirmação e o destrutivo é bloqueado. Técnico: o destrutivo "
                          "pede a palavra EXECUTAR. Laboratório: alterações rodam direto; o profundo confirma e o "
                          "destrutivo pede EXECUTAR. Ajustes finos e listas de bloqueio: policy/comandos.toml.")
        cmd_note.setObjectName("muted")
        cmd_note.setWordWrap(True)
        cl = QVBoxLayout(cmd_box)
        for w in (self.cmd_enabled, self.cmd_profile, cmd_note):
            cl.addWidget(w)
        self.cmd_profile.currentTextChanged.connect(self._save_policy)
        self.cmd_enabled.toggled.connect(self._save_policy)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.addWidget(title)
        lay.addWidget(box)
        lay.addWidget(cmd_box)
        lay.addStretch(1)
        lay.addLayout(slot_row(self))

    def _save_policy(self, *_):
        """Mudança de política só pela interface (nunca pelo modelo): versionada e auditada."""
        from orakion.actions import policy as pol

        home = self.win.ctx.config.home
        cur = pol.load(home)
        name = self.cmd_profile.currentText()
        cur.profile, cur.levels = name, dict(pol.PROFILES[name])
        cur.enabled = self.cmd_enabled.isChecked()
        pol.save(home, cur, self.win.ctx.audit)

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
        # decisão do proprietário (2026-12-11): o ORAK não tem botão de ligar/desligar e se move sozinho
        self.ui.update(orak_enabled=True, orak_reduced_motion=False)
        ctx.chat.interactive = True  # há uma pessoa para confirmar comandos propostos pelo modelo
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
            it = QListWidgetItem(label)
            if not key:  # planejado: discreto, sem texto técnico; a dica e o leitor de tela dizem o estado
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                it.setToolTip(f"Planejado para a fase {phase}. Não disponível nesta versão.")
                it.setData(Qt.ItemDataRole.AccessibleTextRole, f"{label}, planejado")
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
        self.st_ver = QLabel("ORAK")  # marca discreta no canto; a versão fica na dica (pedido do proprietário)
        self.st_ver.setObjectName("status_brand")
        self.st_ver.setToolTip(f"ORAKION AI v{__version__}")
        self.st_ver.setStyleSheet(f"color: {theme.IVORY}; font-size: 12px; font-weight: 300; letter-spacing: 4px; "
                                  "padding-right: 10px;")
        # barra limpa (pedido do proprietário): só o estado do motor e a versão; modelo, rede e tok/s ficam nas
        # dicas, na exportação e no diagnóstico
        self.st_core.setContentsMargins(6, 0, 14, 0)
        self.statusBar().addWidget(self.st_core)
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
        self.orak.rise_changed.connect(self._orak_rise)
        self._rise_base = None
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

    def _orak_rise(self, k: float) -> None:
        """Cena "subir": o ORAK sai do seu canto, sobe flutuando pela janela e volta."""
        central = self.centralWidget()
        if k <= 0.001:
            if self._rise_base is not None:
                self._rise_base = None
                self._place_orak()
            return
        if self._rise_base is None:
            self._rise_base = self.orak.mapTo(central, QPoint(0, 0))
            self.orak.setParent(central)
            self.orak.show()
            self.orak.raise_()
        top = max(0, self._rise_base.y() - min(420, self._rise_base.y() - 24))
        self.orak.move(self._rise_base.x(), round(self._rise_base.y() - k * (self._rise_base.y() - top)))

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
        label, color, tip = engine_status(eng, self.ctx.pool, len(self.ctx.catalog.ready_models()))
        self.st_core.setText(label)
        self.st_core.setStyleSheet(f"color: {color};")
        self.st_core.setToolTip(tip)
        try:
            m = self.ctx.catalog.selected()
            res = eng.get("resident") or []
            names = {x.sha256: x.name for x in self.ctx.catalog.ready_models()}
            loaded = ", ".join(names.get(r["sha256"], "?") for r in res) or "nenhum carregado"
            n_ready = len(names)
            self.st_model.setText(f"{n_ready} modelo(s) · em memória: {loaded}")
            self.st_model.setToolTip(f"Preferência manual: {m.name}. Roteamento: "
                                     f"{'manual' if self.ctx.chat.manual_routing else 'automático'}")
        except OrakionError:
            self.st_model.setText("Modelo: nenhum")
        net = offline_status()
        self.st_net.setText("Offline" if net.get("policy_blocks_egress", True) else "Rede liberada")
        self.st_net.setToolTip(net["label"])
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


def is_send_key(key, modifiers) -> bool:
    """Enter (ou Ctrl+Enter) envia; Shift+Enter insere uma nova linha."""
    if key not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
        return False
    return not (modifiers & Qt.KeyboardModifier.ShiftModifier)


def export_metrics_line(m: dict) -> str:
    """Linha de métricas de uma resposta na conversa exportada (ORA-9)."""
    if m.get("role") != "assistant":
        return ""
    mt = m.get("metrics") or {}
    parts = []
    if mt.get("model_name"):
        parts.append(f"modelo: {mt['model_name']}")
    if mt.get("mode"):
        parts.append(f"modo: {mt['mode']}")
    if mt.get("tokens_per_s") is not None:
        parts.append(f"{mt['tokens_per_s']} tok/s")
    if mt.get("completion_tokens") is not None:
        parts.append(f"{mt['completion_tokens']} tokens")
    if mt.get("total_ms") is not None:
        parts.append(f"tempo total: {mt['total_ms'] / 1000:.1f} s")
    if mt.get("ttft_ms") is not None:
        parts.append(f"primeira palavra: {mt['ttft_ms'] / 1000:.1f} s")
    if m.get("answer_mode") == "resumida":
        parts.append("resumida")
    if m.get("incomplete"):
        parts.append("incompleta")
    if m.get("status") in ("failed", "cancelled"):
        parts.append({"failed": "falhou", "cancelled": "cancelada"}[m["status"]])
    return ("_" + " · ".join(parts) + "_") if parts else ""


def engine_status(health: dict, pool, n_ready: int) -> tuple[str, str, str]:
    """Estado real do motor para a barra (ORA-5): ausente, carregando, falhou, sem modelo ou pronto."""
    if str(health.get("version", "")).startswith("indisponível") or health.get("engine") == "indisponível":
        return "● Motor ausente", theme.ACCENT, "Motor de inferência local não executa: reinstale ou rode o diagnóstico"
    loading = pool.loading() if hasattr(pool, "loading") else None
    if loading:
        frac = loading.get("fraction")
        pct = f" {int(frac * 100)}%" if isinstance(frac, (int, float)) and frac > 0 else ""
        return f"● Carregando{pct}", "#F2C94C", f"Carregando o modelo há {int(loading.get('elapsed_s') or 0)} s"
    fail = getattr(pool, "last_failure", None)
    if fail and not health.get("resident"):
        return "● Falhou", theme.ACCENT, f"Última carga do modelo falhou: {fail.get('error', '')[:300]}"
    if n_ready == 0:
        return "● Sem modelo", "#F2C94C", "Nenhum modelo pronto: instale ou importe um modelo na página Modelos"
    return "● Pronto", "#6FCF97", "Motor de inferência local (llama.cpp) pronto"


def prepare_with_splash(app, ctx) -> dict:
    """Mostra só o ORAK pequeno, em movimento, e carrega o modelo de conversa; volta quando está pronto (ou falhou)."""
    from PySide6.QtCore import QEventLoop

    from orakion.command.splash import SplashScreen

    def frac():
        st = ctx.pool.loading() if ctx.pool else None
        return st.get("fraction") if st else None

    splash = SplashScreen(progress=frac)
    splash.show_centered()
    app.processEvents()
    result: dict = {}
    loop = QEventLoop()

    def work(_progress):
        return ctx.chat.warm_up()

    def done(r):
        result.update(r or {})
        loop.quit()

    def failed(msg):
        result.update(status="failed", error=msg)
        loop.quit()

    run_job(splash, work, done, on_failed=failed)
    loop.exec()
    splash.stop()
    return result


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
    if not shot and "--no-first-run" not in argv:
        from orakion.config import load_config
        from orakion.setup.firstrun import needs_first_run

        cfg_home = load_config(Path(home) if home else None).home
        if needs_first_run(cfg_home):
            from orakion.command.firstrun_dialog import FirstRunDialog

            dlg = FirstRunDialog(Path(home) if home else None)
            if dlg.exec() != FirstRunDialog.DialogCode.Accepted:
                return 0
    try:
        ctx = create_app_context(Path(home) if home else None)
    except OrakionError as e:
        QMessageBox.critical(None, PRODUCT_NAME, e.message)
        return 1
    from orakion import crashlog

    logs_dir = ctx.config.logs_dir
    prev = crashlog.install(logs_dir)
    if not shot and "--no-splash" not in argv:
        warm = prepare_with_splash(app, ctx)  # ORAK digitando até o motor ficar pronto
        if warm.get("status") == "failed":
            ctx.audit.record(actor="system", action="system.warm_up_failed", detail=warm)
    win = MainWindow(ctx)
    win.show()
    if prev and not shot:
        where = prev.get("crash_log") or prev.get("faults_log") or str(logs_dir)
        QMessageBox.information(win, PRODUCT_NAME,
                                "A última sessão do ORAKION terminou de forma inesperada (falha, falta de memória "
                                f"ou queda de energia).\n\nRegistro: {where}")
        ctx.audit.record(actor="system", action="system.previous_session_aborted", detail=prev)
    if shot:
        from PySide6.QtCore import QTimer

        def grab():
            win.grab().save(shot)
            app.quit()

        QTimer.singleShot(2500, grab)
    code = app.exec()
    crashlog.clean_exit(logs_dir)
    return code


if __name__ == "__main__":
    sys.exit(main())
