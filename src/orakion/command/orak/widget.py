"""Renderização e interação do ORAK (QWidget + QPainter, sem dependências externas).

Fidelidade: o corpo é a arte aprovada (base refinada só na região facial) e os olhos CALMOS são a camada original
do pacote. As demais expressões (prestativo, observador, concentrado, preocupado) são desenhadas proceduralmente
nas MESMAS coordenadas da arte (279×409; olhos em (107,148) e (182,148)), seguindo a prancha de expressões.

Rastreamento ocular: somente eventos Qt das janelas do próprio aplicativo (filtro de eventos da aplicação,
restrito à janela hospedeira e suas janelas filhas, como menus). Nenhum hook global, nenhuma leitura do cursor
fora da janela, nenhuma coordenada armazenada ou transmitida — só o alvo atual em memória.
"""

from __future__ import annotations

import math
from importlib import resources

from PySide6.QtCore import QElapsedTimer, QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from orakion.command.orak import pose
from orakion.command.orak.gaze import smooth, target_offset
from orakion.command.orak.idle import Frame, IdleDirector
from orakion.command.orak.idle import params as idle_params
from orakion.command.orak.state import LABELS, OrakState, OrakStateMachine, Snapshot

ART_W, ART_H = 279, 409
EYE_L, EYE_R, EYE_Y = 107.0, 182.0, 148.0
FACE = QPointF((EYE_L + EYE_R) / 2, EYE_Y)
EMBLEM = QPointF(143.0, 289.0)
HEAD_RECT = QRectF(0, 0, ART_W, 252)  # modo recolhido: só a cabeça
CROSSFADE = 0.08  # fração inicial do gesto com transição cruzada da arte original
SIDE_MARGIN = 26.0  # pixels da arte de cada lado: espaço para a manga ao apontar
ACCENT = QColor("#FF4E37")
CORE = QColor("#FFB08A")
HOT = QColor("#FFE6D2")

FPS_ACTIVE, FPS_IDLE, FPS_BUSY = 60, 30, 30  # faixa 30–60 do COMANDO_CLAUDE.md; 0 quando parado
LONG_TASK_S = 20.0  # tarefa longa: animação para e o brilho fica estático e discreto (CPU fica para o modelo)


def _asset(name: str) -> QPixmap:
    ref = resources.files("orakion.command") / "assets" / "orak" / name
    with resources.as_file(ref) as p:
        pm = QPixmap(str(p))
    if pm.isNull():
        raise RuntimeError(f"Asset do ORAK ausente: {name}")
    return pm


def _glow_stroke(p: QPainter, path: QPainterPath, width: float) -> None:
    """Traço luminoso em camadas (brilho moderado, sem flashes)."""
    for w, color, alpha in ((width * 4.2, ACCENT, 28), (width * 2.8, ACCENT, 55), (width * 1.8, ACCENT, 120),
                            (width, CORE, 235), (width * 0.45, HOT, 255)):
        c = QColor(color)
        c.setAlpha(alpha)
        p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)


def _glow_fill(p: QPainter, path: QPainterPath) -> None:
    for w, alpha in ((14, 26), (9, 50), (5, 100)):
        c = QColor(ACCENT)
        c.setAlpha(alpha)
        p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    g = QRadialGradient(path.boundingRect().center(), path.boundingRect().width() / 2)
    g.setColorAt(0, HOT)
    g.setColorAt(0.55, CORE)
    g.setColorAt(1, ACCENT)
    p.setBrush(g)
    p.drawPath(path)


def _eye_path(kind: str, cx: float, cy: float, side: int) -> tuple[QPainterPath, bool]:
    """Forma de um olho em coordenadas da arte. side=-1 esquerdo, +1 direito. Retorna (caminho, preenchido)."""
    path = QPainterPath()
    if kind == "helpful":  # arco ∩ (prestativo / sucesso / orientando)
        path.moveTo(cx - 15, cy + 5)
        path.quadTo(cx, cy - 10, cx + 15, cy + 5)
        return path, False
    if kind == "processing":  # arco ∪ fino (concentrado, olhos semicerrados)
        path.moveTo(cx - 14, cy - 1)
        path.quadTo(cx, cy + 8, cx + 14, cy - 1)
        return path, False
    if kind == "observing":  # pálpebra superior reta e inclinada para o centro (olhar analítico)
        inner = -side
        top_in, top_out = cy - 1 + 2.5, cy - 4
        x_in, x_out = cx + inner * 16, cx - inner * 16
        path.moveTo(x_out, top_out)
        path.lineTo(x_in, top_in)
        path.quadTo(cx, cy + 9, x_out, top_out)
        return path, True
    if kind == "warning":  # cantos internos elevados (preocupação discreta), olho menor
        inner = -side
        x_in, x_out = cx + inner * 13, cx - inner * 13
        path.moveTo(x_out, cy - 1)
        path.lineTo(x_in, cy - 6)
        path.quadTo(cx + inner * 2, cy + 7, x_out, cy - 1)
        return path, True
    if kind == "sleep":  # olhos fechados: traço fino e baixo
        path.moveTo(cx - 13, cy + 3)
        path.quadTo(cx, cy + 8, cx + 13, cy + 3)
        return path, False
    if kind == "sad":  # canto interno bem erguido e olho caído
        inner = -side
        x_in, x_out = cx + inner * 13, cx - inner * 13
        path.moveTo(x_out, cy + 3)
        path.lineTo(x_in, cy - 7)
        path.quadTo(cx + inner * 3, cy + 9, x_out, cy + 3)
        return path, True
    if kind == "angry":  # pálpebra superior descendo forte para o centro
        inner = -side
        x_in, x_out = cx + inner * 15, cx - inner * 15
        path.moveTo(x_out, cy - 8)
        path.lineTo(x_in, cy + 4)
        path.quadTo(cx, cy + 9, x_out, cy - 8)
        return path, True
    if kind == "surprised":  # olhos redondos e abertos
        path.addEllipse(QPointF(cx, cy), 10.5, 12.5)
        return path, True
    raise ValueError(kind)


def _expression_layer(kind: str) -> QPixmap:
    pm = QPixmap(ART_W, ART_H)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for cx, side in ((EYE_L, -1), (EYE_R, 1)):
        path, filled = _eye_path(kind, cx, EYE_Y, side)
        if filled:
            _glow_fill(p, path)
        else:
            _glow_stroke(p, path, 4.2 if kind == "helpful" else 2.6 if kind == "sleep" else 3.2)
    p.end()
    return pm


EXPRESSION = {
    OrakState.IDLE: "calm", OrakState.GUIDING: "helpful", OrakState.OBSERVING: "observing",
    OrakState.PROCESSING: "processing", OrakState.SUCCESS: "helpful", OrakState.WARNING: "warning",
    OrakState.DISABLED: "calm",
}


class OrakWidget(QWidget):
    help_requested = Signal()
    settings_changed = Signal(dict)
    rise_changed = Signal(float)  # cena "subir": fração 0..1 da subida pela janela

    def __init__(self, machine: OrakStateMachine | None = None, *, height: int = 88, reduced_motion: bool = False,
                 collapsed: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.machine = machine or OrakStateMachine()
        self.machine.listeners.append(self._on_state)
        self._snap: Snapshot = self.machine.snapshot()
        self._base = _asset("orak_base_refinada.png")
        self._pose_px = {k: _asset(f"orak_pose_{k}.png") for k in
                         ("corpo_esq", "corpo_dir", "aba_esq", "aba_dir", "gola", "cabeca")}
        self.pose = pose.PoseAnimator()
        self._layers = {"calm": _asset("orak_olhos.png")}
        for k in ("helpful", "processing", "observing", "warning", "sleep", "sad", "angry", "surprised"):
            self._layers[k] = _expression_layer(k)
        self._cache: dict[tuple, QPixmap] = {}
        self.reduced_motion = reduced_motion
        self.collapsed = collapsed
        self.suggestion: str | None = None  # indicador discreto (nunca balão automático)
        self.suggestions_muted = False
        self._target = (0.0, 0.0)
        self._look = (0.0, 0.0)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._last_ms = self._clock.elapsed()
        self._state_since = 0.0
        self._busy_since = 0.0
        self._next_blink = 4.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._fps = 0
        self._hosts: set[int] = set()
        self._kbd_focus = False
        self.frames = 0  # contador para medição de custo (não persistido)
        self.idle = IdleDirector()
        self._frame = Frame()
        self._rise = 0.0
        self.setObjectName("orak")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("ORAK, assistente contextual")
        self.set_height(height)
        self._update_a11y()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ------------------------------------------------------------------ configuração
    def set_height(self, h: int, max_h: int = 112) -> None:
        self._height = max(56, min(int(h), max_h))  # a tela de preparação usa um ORAK grande
        self._apply_size()

    def set_collapsed(self, on: bool) -> None:
        self.collapsed = bool(on)
        self.pose.set_goal(False)
        self.pose.step(1.0, instant=True)
        self._apply_size()
        self.settings_changed.emit({"orak_collapsed": self.collapsed})

    def set_reduced_motion(self, on: bool) -> None:
        self.reduced_motion = bool(on)
        self._kick()
        self.update()
        self.settings_changed.emit({"orak_reduced_motion": self.reduced_motion})

    def _apply_size(self) -> None:
        if self.collapsed:
            h = 40
            w = round(h * ART_W / HEAD_RECT.height()) + 4
        else:
            h = self._height
            w = round(h * (ART_W + 2 * SIDE_MARGIN) / ART_H) + 8
        self.setFixedSize(w, h + 6)
        self._cache.clear()
        self.update()

    def set_suggestion(self, text: str | None) -> None:
        self.suggestion = text
        self._update_a11y()
        self.update()

    # ------------------------------------------------------------------ estado
    def _on_state(self, snap: Snapshot) -> None:
        busy = (OrakState.PROCESSING, OrakState.OBSERVING)
        if snap.state != self._snap.state:
            self._state_since = self._now()
        if snap.state in busy and self._snap.state not in busy:
            self._busy_since = self._now()
            QTimer.singleShot(int(LONG_TASK_S * 1000) + 50, self._long_check)
        self.pose.set_goal(snap.state == OrakState.GUIDING and not self.collapsed)
        self._snap = snap
        self._update_a11y()
        self._kick()
        self.update()

    def _long_check(self) -> None:
        self._kick()
        self.update()

    @property
    def long_task(self) -> bool:
        """Tarefa em curso há mais de LONG_TASK_S: o ORAK fica discreto (sem animação contínua)."""
        return (self._snap.state in (OrakState.PROCESSING, OrakState.OBSERVING)
                and self._now() - self._busy_since >= LONG_TASK_S)

    @property
    def state(self) -> OrakState:
        return self._snap.state

    def _update_a11y(self) -> None:
        label = LABELS[self._snap.state]
        extra = f" — {self._snap.detail}" if self._snap.detail and self._snap.detail != label else ""
        tip = f"ORAK · {label}{extra}\nClique ou Enter: ajuda contextual · botão direito: opções"
        if self.suggestion and not self.suggestions_muted:
            tip += f"\nSugestão disponível: {self.suggestion}"
        self.setToolTip(tip)
        self.setAccessibleDescription(f"{label}{extra}")

    # ------------------------------------------------------------------ olhar (eventos Qt da própria janela)
    def _belongs(self, obj) -> bool:
        if not isinstance(obj, QWidget):
            return False
        host = self.window()
        if host is self:  # ainda sem janela hospedeira
            return False
        top = obj.window()
        for _ in range(8):  # menus/popups pertencentes à janela também contam
            if top is host:
                return True
            parent = top.parentWidget()
            if parent is None:
                return False
            top = parent.window()
        return False

    def eventFilter(self, obj, ev):  # noqa: N802 - API Qt
        et = ev.type()
        if et in (QEvent.Type.MouseMove, QEvent.Type.Polish, QEvent.Type.Leave, QEvent.Type.WindowDeactivate,
                  QEvent.Type.WindowStateChange) and self._belongs(obj):
            if et == QEvent.Type.Polish:
                obj.setMouseTracking(True)  # movimentos sem botão pressionado também chegam
            elif et == QEvent.Type.MouseMove and self.isVisible() and self._snap.state != OrakState.DISABLED:
                self.look_at_global(ev.globalPosition())
            elif et == QEvent.Type.Leave and obj is self.window():
                self.look_center()
            elif et == QEvent.Type.WindowDeactivate and obj is self.window():
                self.look_center()
            elif et == QEvent.Type.WindowStateChange and obj is self.window():
                self._kick()
        return False  # nunca consome eventos: cliques, seleção e rolagem seguem intactos

    def track_window(self) -> None:
        """Ativa rastreamento de movimento em todos os widgets já existentes da janela hospedeira."""
        w = self.window()
        w.setMouseTracking(True)
        for child in w.findChildren(QWidget):
            child.setMouseTracking(True)

    def face_center(self) -> QPointF:
        s, ox, oy = self._layout()
        return QPointF(ox + FACE.x() * s, oy + FACE.y() * s)

    def look_at_global(self, gpos: QPointF) -> None:
        local = self.mapFromGlobal(gpos.toPoint())
        fc = self.face_center()
        self._target = target_offset(fc.x(), fc.y(), local.x(), local.y())
        self._kick()

    def look_center(self) -> None:
        self._target = (0.0, 0.0)
        self._kick()

    # ------------------------------------------------------------------ animação adaptativa
    def _now(self) -> float:
        return self._clock.elapsed() / 1000.0

    def _wanted_fps(self) -> int:
        if not self.isVisible() or self._snap.state == OrakState.DISABLED or self.window().isMinimized():
            return 0
        moving = abs(self._look[0] - self._target[0]) + abs(self._look[1] - self._target[1]) > 0.02
        moving = moving or self.pose.animating
        if self.reduced_motion:
            return FPS_ACTIVE if moving else 0  # sem flutuação/piscada: só acomoda o olhar e para
        if moving or self.idle.scene is not None:
            return FPS_ACTIVE
        if self._snap.state in (OrakState.PROCESSING, OrakState.OBSERVING):
            if self.long_task:
                return 0  # tarefa longa: quadro estático e discreto
            return FPS_BUSY  # sem acelerar durante inferência (CPU fica para o modelo)
        return FPS_IDLE

    def _kick(self) -> None:
        fps = self._wanted_fps()
        if fps == 0:
            self._timer.stop()
        elif fps != self._fps or not self._timer.isActive():
            self._timer.start(round(1000 / fps))
            self._last_ms = self._clock.elapsed()
        self._fps = fps

    def _tick(self) -> None:
        now_ms = self._clock.elapsed()
        dt = (now_ms - self._last_ms) / 1000.0
        self._last_ms = now_ms
        self._idle_step()
        self._look = smooth(self._look, self._target, dt)
        self.pose.step(dt, instant=self.reduced_motion)
        self.machine.tick()  # expira SUCCESS/WARNING
        self.frames += 1
        self.update()
        self._kick()

    def idle_now(self) -> bool:
        """Cenas só em repouso real: sem tarefa, sem gesto, sem ajuda aberta, janela visível."""
        return (self._snap.state == OrakState.IDLE and not self.pose.animating and self.pose.progress == 0
                and not self.reduced_motion and self.isVisible())

    def _idle_step(self) -> None:
        had = self.idle.scene is not None
        scene = self.idle.update(self._now(), self.idle_now())
        fr = idle_params(scene, self._now())
        if self.collapsed:  # só a cabeça: sem subir nem girar o corpo
            fr.rise, fr.scale_x, fr.rot, fr.dy = 0.0, 1.0, 0.0, 0.0
        self._frame = fr
        if fr.look is not None:
            self._target = fr.look
        elif had and scene is None:
            self._target = (0.0, 0.0)
        if fr.rise != self._rise:
            self._rise = fr.rise
            self.rise_changed.emit(fr.rise)

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.track_window()
        self._kick()

    def hideEvent(self, e):  # noqa: N802
        self._timer.stop()
        self._fps = 0
        self._target = self._look = (0.0, 0.0)
        super().hideEvent(e)

    # ------------------------------------------------------------------ desenho
    def _layout(self) -> tuple[float, float, float]:
        src = HEAD_RECT if self.collapsed else QRectF(-SIDE_MARGIN, 0, ART_W + 2 * SIDE_MARGIN, ART_H)
        avail_h = self.height() - 6
        s = min((self.width() - 4) / src.width(), avail_h / src.height())
        ox = (self.width() - src.width() * s) / 2 - src.x() * s
        oy = 3 + (avail_h - src.height() * s) / 2
        return s, ox, oy

    def _scaled(self, key: str, pm: QPixmap, s: float) -> QPixmap:
        dpr = self.devicePixelRatioF()
        ck = (key, round(s, 4), dpr, self.collapsed)
        hit = self._cache.get(ck)
        if hit is None:
            # alfa pré-multiplicado: a interpolação não "vaza" a cor de pixels transparentes nas bordas
            img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            img = img.scaled(max(1, round(ART_W * s * dpr)), max(1, round(ART_H * s * dpr)),
                             Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            hit = QPixmap.fromImage(img)
            hit.setDevicePixelRatio(dpr)
            self._cache[ck] = hit
        return hit

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        s, ox, oy = self._layout()
        t = self._now()
        motion = not self.reduced_motion and self._snap.state != OrakState.DISABLED
        float_y = math.sin(t * 1.5) * 1.5 if motion else 0.0  # 1–2 px de tela
        p.save()
        if self.collapsed:
            p.setClipRect(QRectF(0, 0, self.width(), self.height()))
        p.translate(ox, oy + float_y)
        fr = self._frame if self._snap.state == OrakState.IDLE else Frame()
        if fr.dx or fr.dy or fr.rot or fr.scale_x != 1.0:
            pivot = QPointF(ART_W / 2 * s, ART_H / 2 * s)
            p.translate(pivot + QPointF(fr.dx * s, fr.dy * s))
            p.rotate(fr.rot)
            sx = fr.scale_x if abs(fr.scale_x) > 0.04 else math.copysign(0.04, fr.scale_x or 1.0)
            p.scale(sx, 1.0)
            p.translate(-pivot)
        if motion and not self.collapsed:  # inclinação mínima da cabeça na direção do olhar (≤ 1°)
            pivot = QPointF(ART_W / 2 * s, 250 * s)
            p.translate(pivot)
            p.rotate(self._look[0] / 9.0 * 1.0)
            p.translate(-pivot)
        if self._snap.state == OrakState.DISABLED:
            p.setOpacity(0.45)
        head_rot = fr.head_rot if not self.collapsed else 0.0
        if self.pose.progress > 0 and not self.collapsed:
            self._paint_pose(p, s, t, motion)
        elif head_rot:
            self._paint_pose_layers(p, s, t, False, head_rot=head_rot)
        else:
            p.drawPixmap(0, 0, self._scaled("base", self._base, s))
        self._paint_effects(p, s, t, motion)
        if fr.zzz > 0.02:
            self._paint_zzz(p, s, t, fr.zzz)
        if head_rot:  # os olhos giram junto com a cabeça
            p.translate(FACE * s)
            p.rotate(head_rot)
            p.translate(-FACE * s)
        # olhos: camada independente, deslocada em pixels da arte
        kind = fr.expression or EXPRESSION[self._snap.state]
        p.translate(self._look[0] * s, self._look[1] * s)
        if motion and kind in ("calm", "observing") and self._blinking(t):
            p.translate(0, EYE_Y * s)
            p.scale(1, 0.12)
            p.translate(0, -EYE_Y * s)
        p.drawPixmap(0, 0, self._scaled(kind, self._layers[kind], s))
        p.restore()
        if self.suggestion and not self.suggestions_muted:
            r = max(3.0, self.height() * 0.045)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ACCENT)
            p.drawEllipse(QPointF(self.width() - r - 2, r + 2), r, r)
        if self.hasFocus() and self._kbd_focus:  # contorno só quando o foco veio do teclado
            c = QColor("#F5EDE4")
            c.setAlpha(110)
            p.setPen(QPen(c, 1.2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        p.end()

    def _paint_pose(self, p: QPainter, s: float, t: float, motion: bool) -> None:
        if self.pose.progress >= CROSSFADE:
            self._paint_pose_layers(p, s, t, motion)
            return
        # início/fim do gesto: interpolação linear (alfa pré-multiplicado) entre a arte original e a pose.
        # Com progresso 0 o resultado é exatamente a arte aprovada.
        k = self.pose.progress / CROSSFADE
        dpr = self.devicePixelRatioF()
        m = SIDE_MARGIN * s
        fmt = QImage.Format.Format_ARGB32_Premultiplied
        buf = QImage(round((ART_W * s + 2 * m) * dpr), round(ART_H * s * dpr), fmt)
        buf.setDevicePixelRatio(dpr)
        buf.fill(Qt.GlobalColor.transparent)
        q = QPainter(buf)
        q.setRenderHints(p.renderHints())
        q.translate(m, 0)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        q.setOpacity(1 - k)
        q.drawPixmap(0, 0, self._scaled("base", self._base, s))
        layer = QImage(buf.size(), fmt)
        layer.setDevicePixelRatio(dpr)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHints(p.renderHints())
        lp.translate(m, 0)
        self._paint_pose_layers(lp, s, t, motion)
        lp.end()
        q.setOpacity(k)
        q.translate(-m, 0)
        q.drawImage(0, 0, layer)
        q.end()
        p.drawImage(QPointF(-m, 0), buf)

    def _paint_zzz(self, p: QPainter, s: float, t: float, alpha: float) -> None:
        """Três 'z' subindo ao lado do anel durante o cochilo."""
        from PySide6.QtGui import QFont

        for i in range(3):
            k = ((t * 0.45) + i / 3) % 1.0
            c = QColor("#F5EDE4")
            c.setAlpha(int(200 * alpha * (1 - k)))
            f = QFont()
            f.setPixelSize(max(6, int((16 + 10 * k) * s)))
            f.setBold(True)
            p.setFont(f)
            p.setPen(c)
            p.drawText(QPointF((228 + 22 * k + 6 * i) * s, (70 - 60 * k) * s), "z")

    def _paint_pose_layers(self, p: QPainter, s: float, t: float, motion: bool, head_rot: float = 0.0) -> None:
        """Corpo sem a aba + aba sob transformação afim + gola + cabeça (a manga passa sob a gola e o anel)."""
        side = self.pose.side
        elev = self.pose.elev + (0.6 * math.sin(t * 5.0) if motion and self.pose.progress >= 1.0 else 0.0)
        src, dst = pose.triangles(side, self.pose.progress, elev)
        a, b, c, d, ex, fy = pose.affine(src, dst)
        p.drawPixmap(0, 0, self._scaled(f"corpo_{side}", self._pose_px[f"corpo_{side}"], s))
        p.save()
        # afim conjugado à escala: a textura pré-escalada (nítida) recebe só rotação/cisalhamento leves
        p.setTransform(QTransform(a, b, c, d, ex * s, fy * s), True)
        p.drawPixmap(0, 0, self._scaled(f"aba_{side}", self._pose_px[f"aba_{side}"], s))
        p.restore()
        p.drawPixmap(0, 0, self._scaled("gola", self._pose_px["gola"], s))
        if head_rot:
            p.save()
            p.translate(FACE * s)
            p.rotate(head_rot)
            p.translate(-FACE * s)
        p.drawPixmap(0, 0, self._scaled("cabeca", self._pose_px["cabeca"], s))
        if head_rot:
            p.restore()


    # ------------------------------------------------------------------ gesto de apontar
    def shoulder_global(self, side: str = "esq") -> QPointF:
        s, ox, oy = self._layout()
        px, py = pose.meta()[side]["pivo"]
        return QPointF(self.mapToGlobal(QPointF(ox + px * s, oy + py * s).toPoint()))

    def point_at(self, target_global: QPointF | None) -> None:
        """Direciona o gesto para um ponto de tela (alvo destacado ou painel). Não move nem clica em nada."""
        sh = self.shoulder_global("esq")
        side, elev = pose.aim((sh.x(), sh.y()), None if target_global is None else
                              (target_global.x(), target_global.y()))
        if side == "dir":
            sh = self.shoulder_global("dir")
            side, elev = pose.aim((sh.x(), sh.y()), (target_global.x(), target_global.y()))
        self.pose.set_goal(self._snap.state == OrakState.GUIDING and not self.collapsed, side, elev)
        self._kick()

    def _blinking(self, t: float) -> bool:
        if t >= self._next_blink + 0.14:
            # próxima piscada entre 4 e 9 s (pseudoaleatório determinístico pelo tempo)
            self._next_blink = t + 4.0 + (math.sin(t * 12.9898) * 43758.5453 % 1.0 + 1.0) % 1.0 * 5.0
        return self._next_blink <= t < self._next_blink + 0.14

    def _paint_effects(self, p: QPainter, s: float, t: float, motion: bool) -> None:
        st = self._snap.state
        age = t - self._state_since
        long_task = self.long_task
        motion = motion and not long_task
        if st in (OrakState.PROCESSING, OrakState.GUIDING, OrakState.SUCCESS) and not self.collapsed:
            pulse = 0.5 + 0.5 * math.sin(t * 3.0) if (motion and st == OrakState.PROCESSING) else 0.6
            if long_task:
                pulse = 0.1  # brilho baixo e fixo
            g = QRadialGradient(EMBLEM * s, 16 * s)
            c = QColor(ACCENT)
            c.setAlpha(int(70 + 80 * pulse))
            g.setColorAt(0, c)
            c2 = QColor(ACCENT)
            c2.setAlpha(0)
            g.setColorAt(1, c2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(EMBLEM * s, 16 * s, 16 * s)
        if st == OrakState.OBSERVING and motion:  # arcos de varredura discretos ao redor do anel
            c = QColor(ACCENT)
            c.setAlpha(120)
            p.setPen(QPen(c, max(1.0, 3.2 * s), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = QRectF((FACE.x() - 132) * s, (FACE.y() - 140) * s, 264 * s, 264 * s)
            start = int((t * 70) % 360 * 16)
            p.drawArc(r, start, 50 * 16)
            p.drawArc(r, start + 180 * 16, 30 * 16)
        if st == OrakState.SUCCESS and motion and age < 1.2 and not self.collapsed:  # um único anel suave na base
            k = age / 1.2
            c = QColor(ACCENT)
            c.setAlpha(int(140 * (1 - k)))
            p.setPen(QPen(c, max(1.0, 2.5 * s)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(129 * s, 395 * s), (40 + 50 * k) * s, (6 + 7 * k) * s)

    # ------------------------------------------------------------------ interação
    def focusInEvent(self, e):  # noqa: N802
        self._kbd_focus = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                         Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):  # noqa: N802
        self._kbd_focus = False
        super().focusOutEvent(e)
        self.update()

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.machine.acknowledge()
            self.help_requested.emit()
            e.accept()
        else:
            super().mousePressEvent(e)

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.machine.acknowledge()
            self.help_requested.emit()
            e.accept()
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):  # noqa: N802
        m = QMenu(self)
        a_help = QAction("Ajuda contextual", m)
        a_help.triggered.connect(self.help_requested.emit)
        a_col = QAction("Expandir" if self.collapsed else "Recolher", m)
        a_col.triggered.connect(lambda: self.set_collapsed(not self.collapsed))
        for a in (a_help, a_col):  # sem ligar/desligar: o ORAK fica sempre presente (decisão do proprietário)
            m.addAction(a)
        m.exec(e.globalPos())
