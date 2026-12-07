"""Painel de ajuda contextual do ORAK e destaque de controles.

- Abre somente por ação explícita (clique/Enter no ORAK). Nunca abre sozinho.
- Mostra tópicos verificados da tela ativa (help.py). "Mostrar" destaca o controle; "Ir para" navega —
  ambos só com clique do usuário. Nenhuma ação operacional é executada pelo ORAK.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from orakion.command import theme
from orakion.command.orak.help import HelpTopic, topics_for


class HighlightOverlay(QWidget):
    """Contorno discreto ao redor de um controle; transparente a eventos de mouse."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._rect = QRect()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clear)
        self.hide()

    def show_for(self, target: QWidget, ms: int = 2600) -> None:
        host = self.parentWidget()
        top_left = target.mapTo(host, target.rect().topLeft())
        self._rect = QRect(top_left, target.size()).adjusted(-4, -4, 4, 4)
        self.setGeometry(host.rect())
        self.raise_()
        self.show()
        self.update()
        self._timer.start(ms)

    def clear(self) -> None:
        self.hide()

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(theme.ACCENT)
        c.setAlpha(210)
        p.setPen(QPen(c, 2))
        p.drawRoundedRect(self._rect, 8, 8)
        c.setAlpha(40)
        p.setPen(QPen(c, 6))
        p.drawRoundedRect(self._rect, 8, 8)


class OrakHelpPanel(QFrame):
    show_target = Signal(str)  # objectName
    navigate = Signal(str)  # chave da página
    mute_changed = Signal(bool)
    closed = Signal()

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setObjectName("orakPanel")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            f"QFrame#orakPanel {{ background: {theme.PANEL_2}; border: 1px solid {theme.BORDER}; "
            "border-radius: 10px; }"
            f"QLabel#orakTitle {{ color: {theme.IVORY}; font-weight: 600; letter-spacing: 2px; }}"
            f"QLabel#orakText {{ color: {theme.TEXT}; }}"
            "QLabel, QCheckBox { background: transparent; }"
            f"QListWidget {{ border: none; background: transparent; }}"
            f"QListWidget::item:selected {{ background: {theme.SELECT}; border-left: 2px solid {theme.ACCENT}; }}")
        self.setAccessibleName("Ajuda contextual do ORAK")
        self.setFixedWidth(360)
        title = QLabel("ORAK · AJUDA")
        title.setObjectName("orakTitle")
        close = QPushButton("Fechar")
        close.clicked.connect(self.close_panel)
        head = QHBoxLayout()
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(close)
        self.list = QListWidget()
        self.list.setAccessibleName("Tópicos de ajuda")
        self.list.setFixedHeight(150)
        self.list.currentItemChanged.connect(self._show_topic)
        self.text = QLabel()
        self.text.setObjectName("orakText")
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.btn_show = QPushButton("Mostrar na tela")
        self.btn_show.clicked.connect(lambda: self._topic and self._topic.target and
                                      self.show_target.emit(self._topic.target))
        self.btn_go = QPushButton("Ir para")
        self.btn_go.clicked.connect(lambda: self._topic and self._topic.page and self.navigate.emit(self._topic.page))
        self.mute = QCheckBox("Silenciar sugestões")
        self.mute.toggled.connect(self.mute_changed.emit)
        acts = QHBoxLayout()
        acts.addWidget(self.btn_show)
        acts.addWidget(self.btn_go)
        acts.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addLayout(head)
        lay.addWidget(self.list)
        lay.addWidget(self.text)
        lay.addWidget(self.status)
        lay.addLayout(acts)
        lay.addWidget(self.mute)
        self._topic: HelpTopic | None = None
        self._return_focus: QWidget | None = None
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)  # Esc fecha mesmo com o foco na lista
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self.close_panel)
        self.hide()

    def open_for(self, page: str, anchor: QWidget, *, focus_topic: str | None = None, muted: bool = False) -> None:
        fw = QApplication.focusWidget()
        self._return_focus = fw if fw is not None and not self.isAncestorOf(fw) else None
        self.list.blockSignals(True)
        self.list.clear()
        sel = 0
        for i, t in enumerate(topics_for(page, focus_topic)):
            it = QListWidgetItem(t.title + ("  · Planejado" if t.status != "Implementada" else ""))
            it.setData(Qt.ItemDataRole.UserRole, t)
            self.list.addItem(it)
            if t.id == focus_topic:
                sel = i
        self.list.blockSignals(False)
        self.mute.blockSignals(True)
        self.mute.setChecked(muted)
        self.mute.blockSignals(False)
        self.list.setCurrentRow(sel)
        self._show_topic(self.list.currentItem())
        self.adjustSize()
        host = self.parentWidget()
        a = anchor.mapTo(host, anchor.rect().topLeft())
        x = max(8, min(a.x() + anchor.width() - self.width(), host.width() - self.width() - 8))
        y = max(8, a.y() - self.height() - 8)
        self.move(x, y)
        self.raise_()
        self.show()
        self.list.setFocus()

    def _show_topic(self, item) -> None:
        t: HelpTopic | None = item.data(Qt.ItemDataRole.UserRole) if item else None
        self._topic = t
        self.text.setText(t.text if t else "")
        self.status.setText(f"Status: {t.status}" if t else "")
        self.btn_show.setEnabled(bool(t and t.target))
        self.btn_go.setEnabled(bool(t and t.page))

    def close_panel(self) -> None:
        prev = self._return_focus
        self._return_focus = None
        if self.isAncestorOf(QApplication.focusWidget()) and prev is not None and prev.isVisible():
            prev.setFocus(Qt.FocusReason.OtherFocusReason)  # devolve o foco antes de ocultar (sem "Tab" implícito)
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.close_panel()
            e.accept()
        else:
            super().keyPressEvent(e)
