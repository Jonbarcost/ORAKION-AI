"""Caixa de diálogo do ORAK (ajuda contextual) e destaque de controles — redesenho M-0003.

- Abre somente por ação explícita (clique/Enter no ORAK). Nunca abre sozinho.
- Visual: cartão escuro translúcido com profundidade sutil (sombra pintada, sem efeitos pesados), cantos
  arredondados, tipografia leve, uma ponta discreta apontando para o ORAK, botões compactos.
- Conteúdo progressivo: primeiro o tópico da tela; "Outros tópicos" expande a lista.
- Posição adaptativa: acima do ORAK quando há espaço; senão abaixo; sempre dentro da janela.
- Entrada (160 ms, opacidade + deslocamento de 6 px) e saída (120 ms) animadas; desligadas no movimento reduzido.
  Ao fechar, o painel fica oculto IMEDIATAMENTE (foco e estado coerentes) e só uma imagem dele desvanece.
- "Mostrar" destaca o controle; "Ir para" navega — ambos só com clique do usuário. Nenhuma ação operacional é
  executada pelo ORAK.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QGraphicsOpacityEffect,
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

SHADOW = 14  # margem reservada à sombra pintada
TAIL = 8  # altura da ponta que aponta para o ORAK
RADIUS = 14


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


class _Ghost(QLabel):
    """Imagem do painel que desvanece ao fechar (o painel real já está oculto)."""

    def __init__(self, host: QWidget, panel: QWidget):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setPixmap(panel.grab())
        self.setGeometry(panel.geometry())
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        self._anim = QPropertyAnimation(eff, b"opacity", self)
        self._anim.setDuration(120)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._anim.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self._anim.start()


class OrakHelpPanel(QWidget):
    show_target = Signal(str)  # objectName
    navigate = Signal(str)  # chave da página
    mute_changed = Signal(bool)
    closed = Signal()

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setObjectName("orakPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAutoFillBackground(False)
        self.setAccessibleName("Ajuda contextual do ORAK")
        self.reduced_motion = False
        self._tail_up = False  # ponta para cima (painel abaixo do ORAK)
        self._tail_x = 0.0
        self.setStyleSheet(
            "QWidget#orakPanel { background: transparent; }"
            f"QLabel#orakEyebrow {{ color: {theme.MUTED}; letter-spacing: 2px; font-size: 10px; }}"
            f"QLabel#orakTitle {{ color: {theme.IVORY}; font-size: 14px; font-weight: 600; }}"
            f"QLabel#orakText {{ color: {theme.TEXT}; font-size: 12.5px; }}"
            f"QLabel#orakStatus {{ color: {theme.MUTED}; font-size: 11px; }}"
            "QLabel, QCheckBox { background: transparent; }"
            f"QCheckBox {{ color: {theme.MUTED}; font-size: 11px; spacing: 6px; }}"
            "QPushButton#orakClose { border: none; border-radius: 11px; color: " + theme.MUTED + "; font-size: 15px;"
            " background: transparent; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }"
            "QPushButton#orakClose:hover, QPushButton#orakClose:focus { background: rgba(255,255,255,0.08); color: "
            + theme.IVORY + "; }"
            # "border: none" faz o Qt ignorar o raio: a borda é da mesma cor do fundo
            f"QPushButton#orakPrimary {{ background: {theme.ACCENT}; color: white; border: 1px solid {theme.ACCENT};"
            " border-radius: 12px;"
            " padding: 4px 12px; font-size: 12px; font-weight: 600; }"
            f"QPushButton#orakPrimary:hover {{ background: {theme.ACCENT_HOVER}; border-color: {theme.ACCENT_HOVER}; }}"
            "QPushButton#orakPrimary:disabled { background: rgba(255,255,255,0.08); border-color: transparent; color: "
            + theme.MUTED + "; }"
            "QPushButton#orakGhost, QPushButton#orakLink { background: transparent; color: " + theme.TEXT + ";"
            " border: 1px solid rgba(255,255,255,0.14); border-radius: 12px; padding: 4px 12px; font-size: 12px; }"
            "QPushButton#orakLink { border: none; color: " + theme.MUTED + "; padding: 2px 4px; }"
            "QPushButton#orakGhost:hover, QPushButton#orakLink:hover { color: " + theme.IVORY + "; }"
            "QPushButton#orakGhost:disabled { color: rgba(255,255,255,0.25); border-color: rgba(255,255,255,0.06); }"
            "QPushButton#orakPrimary:focus { border: 1px solid " + theme.IVORY + "; border-radius: 12px; }"
            "QPushButton#orakGhost:focus, QPushButton#orakLink:focus { border: 1px solid " + theme.IVORY + ";"
            " border-radius: 12px; }"
            "QListWidget { border: none; background: transparent; outline: none; font-size: 12px; }"
            f"QListWidget::item {{ color: {theme.MUTED}; padding: 4px 8px; border-radius: 8px; }}"
            "QListWidget::item:hover { background: rgba(255,255,255,0.05); color: " + theme.TEXT + "; }"
            "QListWidget::item:selected { background: rgba(255,255,255,0.08); color: " + theme.IVORY + "; }")
        self.setFixedWidth(340 + 2 * SHADOW)
        eyebrow = QLabel(f'<span style="color:{theme.ACCENT}">●</span>&nbsp;&nbsp;ORAK')
        eyebrow.setObjectName("orakEyebrow")
        close = QPushButton("×")
        close.setObjectName("orakClose")
        close.setToolTip("Fechar (Esc)")
        close.setAccessibleName("Fechar ajuda")
        close.clicked.connect(self.close_panel)
        head = QHBoxLayout()
        head.addWidget(eyebrow)
        head.addStretch(1)
        head.addWidget(close)
        self.title = QLabel()
        self.title.setObjectName("orakTitle")
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setObjectName("orakText")
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel()
        self.status.setObjectName("orakStatus")
        self.btn_show = QPushButton("Mostrar")
        self.btn_show.setObjectName("orakPrimary")
        self.btn_show.setToolTip("Destaca o controle na tela")
        self.btn_show.clicked.connect(lambda: self._topic and self._topic.target and
                                      self.show_target.emit(self._topic.target))
        self.btn_go = QPushButton("Ir para")
        self.btn_go.setObjectName("orakGhost")
        self.btn_go.clicked.connect(lambda: self._topic and self._topic.page and self.navigate.emit(self._topic.page))
        self.more = QPushButton("Outros tópicos ▾")
        self.more.setObjectName("orakLink")
        self.more.setCheckable(True)
        self.more.toggled.connect(self._toggle_more)
        acts = QHBoxLayout()
        acts.setSpacing(6)
        acts.addWidget(self.btn_show)
        acts.addWidget(self.btn_go)
        acts.addStretch(1)
        acts.addWidget(self.more)
        self.list = QListWidget()
        self.list.setAccessibleName("Tópicos de ajuda")
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._show_topic)
        self.mute = QCheckBox("Silenciar sugestões")
        self.mute.toggled.connect(self.mute_changed.emit)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SHADOW + 16, SHADOW + 10, SHADOW + 16, SHADOW + 12 + TAIL)
        lay.setSpacing(6)
        lay.addLayout(head)
        lay.addWidget(self.title)
        lay.addWidget(self.text)
        lay.addWidget(self.status)
        lay.addSpacing(4)
        lay.addLayout(acts)
        lay.addWidget(self.list)
        lay.addWidget(self.mute)
        self._lay = lay
        self._topic: HelpTopic | None = None
        self._return_focus: QWidget | None = None
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(1.0)
        self.setGraphicsEffect(self._fx)
        self._fade = QPropertyAnimation(self._fx, b"opacity", self)
        self._fade.setDuration(160)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(160)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)  # Esc fecha mesmo com o foco na lista
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self.close_panel)
        self.list.hide()
        self.mute.hide()
        self.hide()

    # ------------------------------------------------------------------ conteúdo
    def _toggle_more(self, on: bool) -> None:
        self.more.setText("Menos ▴" if on else "Outros tópicos ▾")
        rows = min(self.list.count(), 6)
        self.list.setFixedHeight(rows * 26 + 6)
        self.list.setVisible(on)
        self.mute.setVisible(on)
        self.adjustSize()
        if self.isVisible():
            self._place(self._anchor)
        if on:
            self.list.setFocus()

    def open_for(self, page: str, anchor: QWidget, *, focus_topic: str | None = None, muted: bool = False) -> None:
        fw = QApplication.focusWidget()
        self._return_focus = fw if fw is not None and not self.isAncestorOf(fw) else None
        self._anchor = anchor
        self.list.blockSignals(True)
        self.list.clear()
        sel = 0
        for i, t in enumerate(topics_for(page, focus_topic)):
            it = QListWidgetItem(t.title + ("  · Planejado" if t.status != "Implementada" else ""))
            it.setData(Qt.ItemDataRole.UserRole, t)
            it.setToolTip(t.text)
            self.list.addItem(it)
            if t.id == focus_topic:
                sel = i
        self.list.blockSignals(False)
        self.mute.blockSignals(True)
        self.mute.setChecked(muted)
        self.mute.blockSignals(False)
        self.more.blockSignals(True)
        self.more.setChecked(False)
        self.more.blockSignals(False)
        self._toggle_more(False)
        self.list.setCurrentRow(sel)
        self._show_topic(self.list.currentItem())
        self.adjustSize()
        end = self._place(anchor)
        self.raise_()
        self.show()
        if self.reduced_motion:
            self._fx.setOpacity(1.0)
        else:
            start = QPoint(end.x(), end.y() + (-6 if self._tail_up else 6))
            self.move(start)
            self._slide.stop()
            self._slide.setStartValue(start)
            self._slide.setEndValue(end)
            self._fade.stop()
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._slide.start()
            self._fade.start()
        (self.btn_show if self.btn_show.isEnabled() else self.btn_go).setFocus()

    def _place(self, anchor: QWidget) -> QPoint:
        """Acima do ORAK se couber; senão abaixo. Sempre dentro da janela; a ponta aponta para o ORAK."""
        host = self.parentWidget()
        a = anchor.mapTo(host, QPoint(0, 0))
        w, h = self.width(), self.sizeHint().height()
        self.resize(w, h)
        x = max(0, min(a.x() + anchor.width() // 2 - w + SHADOW + 48, host.width() - w))
        above = a.y() - h + SHADOW - 4
        self._tail_up = above < 0
        y = a.y() + anchor.height() - SHADOW + 4 if self._tail_up else above
        y = max(0, min(y, host.height() - h))
        self._tail_x = float(min(max(a.x() + anchor.width() / 2 - x, SHADOW + RADIUS + 8),
                                 w - SHADOW - RADIUS - 8))
        lay = self._lay
        m = lay.contentsMargins()
        if self._tail_up:
            lay.setContentsMargins(m.left(), SHADOW + 10 + TAIL, m.right(), SHADOW + 12)
        else:
            lay.setContentsMargins(m.left(), SHADOW + 10, m.right(), SHADOW + 12 + TAIL)
        pos = QPoint(x, y)
        self.move(pos)
        self.update()
        return pos

    def _show_topic(self, item) -> None:
        t: HelpTopic | None = item.data(Qt.ItemDataRole.UserRole) if item else None
        self._topic = t
        self.title.setText(t.title if t else "")
        self.text.setText(t.text if t else "")
        self.status.setText("" if not t or t.status == "Implementada" else f"Status: {t.status}")
        self.status.setVisible(bool(t and t.status != "Implementada"))
        self.btn_show.setEnabled(bool(t and t.target))
        self.btn_go.setEnabled(bool(t and t.page))
        if self.isVisible():
            self.adjustSize()

    # ------------------------------------------------------------------ fechar
    def close_panel(self) -> None:
        if not self.isVisible():
            return
        prev = self._return_focus
        self._return_focus = None
        if self.isAncestorOf(QApplication.focusWidget()) and prev is not None and prev.isVisible():
            prev.setFocus(Qt.FocusReason.OtherFocusReason)  # devolve o foco antes de ocultar (sem "Tab" implícito)
        self._slide.stop()
        self._fade.stop()
        if not self.reduced_motion and self.parentWidget() is not None:
            self._fx.setOpacity(1.0)
            _Ghost(self.parentWidget(), self)
        self.hide()
        self.closed.emit()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.close_panel()
            e.accept()
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------------ pintura
    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(self.rect()).adjusted(SHADOW, SHADOW + (TAIL if self._tail_up else 0), -SHADOW,
                                            -SHADOW - (0 if self._tail_up else TAIL))
        path = QPainterPath()
        path.addRoundedRect(card, RADIUS, RADIUS)
        tx = self._tail_x
        tail = QPainterPath()
        if self._tail_up:
            tail.moveTo(tx - TAIL, card.top() + 1)
            tail.lineTo(tx, card.top() - TAIL)
            tail.lineTo(tx + TAIL, card.top() + 1)
        else:
            tail.moveTo(tx - TAIL, card.bottom() - 1)
            tail.lineTo(tx, card.bottom() + TAIL)
            tail.lineTo(tx + TAIL, card.bottom() - 1)
        tail.closeSubpath()
        shape = path.united(tail)
        # sombra suave: camadas concêntricas de baixa opacidade (barato, sem QGraphicsEffect)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW, 0, -2):
            c = QColor(0, 0, 0, int(26 * (1 - i / SHADOW) ** 2) + 2)
            p.setBrush(c)
            p.drawRoundedRect(card.adjusted(-i / 2, -i / 2 + 3, i / 2, i / 2 + 3), RADIUS + i / 2, RADIUS + i / 2)
        g = QLinearGradient(card.topLeft(), card.bottomLeft())
        top = QColor(theme.PANEL_2)
        top.setAlpha(238)
        bottom = QColor(theme.NAVY)
        bottom.setAlpha(242)
        g.setColorAt(0, top)
        g.setColorAt(1, bottom)
        p.setBrush(g)
        p.drawPath(shape)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.drawPath(shape)
