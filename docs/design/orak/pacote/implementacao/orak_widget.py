"""Protótipo nativo PySide6 do ORAK. Não é o componente final homologado.
Execução de demonstração: python implementacao/orak_widget.py
Requer PySide6 previamente instalado (sem downloads durante execução).
"""
from pathlib import Path
import math
import sys
from PySide6.QtCore import Qt, QEvent, QPointF, QRectF, QTimer, QElapsedTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QTextEdit, QPushButton

ASSETS = Path(__file__).resolve().parents[1] / 'assets' / 'orak'

class OrakWidget(QWidget):
    def __init__(self, host, parent=None):
        super().__init__(parent or host)
        self.host = host
        self.setFixedSize(88, 112)
        self.setToolTip('ORAK — Abrir ajuda contextual')
        self.setAccessibleName('ORAK, assistente contextual')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.base = QPixmap(str(ASSETS / 'orak_base_animavel.png'))
        self.eyes = QPixmap(str(ASSETS / 'orak_olhos.png'))
        if self.base.isNull() or self.eyes.isNull():
            raise RuntimeError('Assets ORAK não encontrados')
        self.target = QPointF()
        self.look = QPointF()
        self.motion = True
        self.clock = QElapsedTimer(); self.clock.start()
        self.timer = QTimer(self); self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        # Eventos do aplicativo, filtrados para a janela hospedeira. Sem hook global.
        QApplication.instance().installEventFilter(self)
        self.enable_tracking(host)
        self.timer.start()

    def enable_tracking(self, widget):
        widget.setMouseTracking(True)
        for child in widget.findChildren(QWidget):
            child.setMouseTracking(True)

    def eventFilter(self, obj, event):
        if not isinstance(obj, QWidget) or obj.window() != self.host.window():
            return False
        if event.type() == QEvent.Type.MouseMove:
            p = self.mapFromGlobal(event.globalPosition().toPoint())
            cx, cy = self.width()/2, self.height()*.38
            dx, dy = p.x()-cx, p.y()-cy
            d = max(24., math.hypot(dx,dy))
            self.target = QPointF(10*dx/d, 7*dy/d) if self.motion else QPointF()
        elif event.type() == QEvent.Type.WindowDeactivate or (obj == self.host and event.type() == QEvent.Type.Leave):
            self.target = QPointF()
        return False

    def tick(self):
        self.look += (self.target-self.look)*.18
        self.update()

    def set_motion_enabled(self, enabled):
        self.motion = bool(enabled)
        self.target = QPointF(); self.look = QPointF()
        if enabled and self.isVisible(): self.timer.start()
        else: self.timer.stop()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.motion: self.timer.start()

    def hideEvent(self, event):
        self.timer.stop(); self.target = QPointF(); self.look = QPointF()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t = self.clock.elapsed()/1000
        float_y = math.sin(t*1.6)*1.5 if self.motion else 0
        scale = min(self.width()/self.base.width(), (self.height()-6)/self.base.height())
        w, h = self.base.width()*scale, self.base.height()*scale
        painter.translate((self.width()-w)/2, (self.height()-h)/2+float_y)
        painter.scale(scale, scale)
        painter.drawPixmap(0,0,self.base)
        # Camada ocular independente. Deslocamento em pixels da arte original.
        painter.translate(self.look)
        # Piscada breve e discreta. Sem piscar quando movimento reduzido estiver ativo.
        blink = self.motion and (t % 6.7) > 6.56
        if blink:
            painter.translate(0,148); painter.scale(1,.15); painter.translate(0,-148)
        painter.drawPixmap(0,0,self.eyes)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.host.show_orak_help()  # adaptar ao controlador de ajuda real
            event.accept()
        else: super().mousePressEvent(event)

class Demo(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('ORAK — protótipo de integração'); self.resize(700,450)
        self.setStyleSheet('QWidget { background: #0B1221; color: #F5EDE4; } QTextEdit { background: #142338; border: 1px solid #36465d; border-radius: 7px; }')
        lay = QVBoxLayout(self); self.label = QLabel('Mova o cursor dentro da janela. Clique no ORAK para abrir a ajuda.'); lay.addWidget(self.label)
        lay.addWidget(QTextEdit('Área de conversa de demonstração.'))
        self.orak = OrakWidget(self); lay.addWidget(self.orak, alignment=Qt.AlignmentFlag.AlignRight)
        button=QPushButton('Alternar movimento reduzido'); lay.addWidget(button); button.clicked.connect(lambda: self.orak.set_motion_enabled(not self.orak.motion))
        self.orak.enable_tracking(self)
    def show_orak_help(self): self.label.setText('ORAK: estou aqui para orientar você. Esta é uma demonstração local.')

if __name__ == '__main__':
    app = QApplication(sys.argv); w=Demo(); w.show(); sys.exit(app.exec())
