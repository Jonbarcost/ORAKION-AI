"""Vídeo real do ORAK acompanhando o cursor e medição de custo (CPU/RAM) com o ORAK ligado e desligado.

Executa a aplicação real (MainWindow) num servidor X virtual (Xvfb, plataforma Qt "xcb"). O cursor do servidor X
é movido por QCursor.setPos — o X gera MotionNotify reais, que chegam à janela pelo caminho normal de eventos;
o ORAK não lê a posição global do cursor (o código do produto não usa QCursor.pos). A gravação é feita por
ffmpeg x11grab com o ponteiro desenhado (-draw_mouse 1). O roteiro de movimento é código de demonstração,
não do produto.

Uso:
  python scripts/orak_demo_video.py video SAIDA.mp4
  python scripts/orak_demo_video.py measure SAIDA.json
Requer: Xvfb, ffmpeg (somente para 'video'), PySide6. Nenhum acesso à rede.
"""

from __future__ import annotations

import json
import math
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREEN = (1440, 900)
WIN = (1280, 800)


# ---------------------------------------------------------------------------------------------- processo-filho (Qt)
def child(mode: str, info_path: str) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    os.environ.setdefault("ORAKION_RAM_AVAILABLE_GIB", "32")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from orakion.app import create_app_context
    from orakion.command.app import STYLE, MainWindow

    app = QApplication([])
    app.setStyleSheet(STYLE)
    ctx = create_app_context(Path(tempfile.mkdtemp(prefix="orak-demo-")))
    win = MainWindow(ctx)
    win.move(0, 0)
    win.resize(*WIN)
    win.show()
    win.activateWindow()

    def pump(ms: int) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.004)

    pump(800)
    o = win.orak
    g = o.mapToGlobal(QPoint(0, 0))
    info = {"orak": [g.x(), g.y(), o.width(), o.height()], "window": [win.x(), win.y(), win.width(), win.height()]}

    def glide(points, seconds_each=1.1, hold=0.35):
        cur = QCursor.pos()  # roteiro de demonstração (fora do produto)
        x0, y0 = cur.x(), cur.y()
        for x1, y1 in points:
            n = max(1, int(seconds_each * 60))
            for i in range(1, n + 1):
                k = 0.5 - 0.5 * math.cos(math.pi * i / n)  # aceleração suave
                QCursor.setPos(round(x0 + (x1 - x0) * k), round(y0 + (y1 - y0) * k))
                pump(16)
            x0, y0 = x1, y1
            pump(int(hold * 1000))

    if mode == "video":
        Path(info_path).write_text(json.dumps(info))
        while not Path(info_path + ".go").exists():  # espera o ffmpeg começar
            pump(50)
        pump(600)
        ox, oy = g.x() + o.width() // 2, g.y() + o.height() // 3
        QCursor.setPos(640, 400)
        pump(900)
        glide([(120, 60), (640, 40), (1240, 60), (1240, 420), (1180, 640), (ox - 160, oy),  # volta pela janela
               (ox - 40, oy - 70), (ox + 30, oy - 70), (ox + 30, oy + 40), (ox - 50, oy + 40)], 1.0)
        glide([(640, 420), (200, 720), (60, 400)], 1.2)
        for i in range(90):  # círculo amplo no centro da janela
            a = 2 * math.pi * i / 90
            QCursor.setPos(round(640 + 420 * math.cos(a)), round(400 + 280 * math.sin(a)))
            pump(30)
        glide([(1400, 870)], 1.0, hold=1.6)  # sai da janela: o olhar volta ao centro
        glide([(900, 500)], 0.8, hold=0.6)
        glide([(ox, oy + 10)], 0.9, hold=0.5)
        QTest.mouseClick(o, Qt.MouseButton.LeftButton)
        pump(2000)  # painel aberto por clique: o ORAK ergue a manga na direção do painel
        lst = win.help_panel.list
        ids = [lst.item(i).data(Qt.ItemDataRole.UserRole).id for i in range(lst.count())]
        lst.setCurrentRow(ids.index("cancelar"))
        pump(600)
        win.help_panel.btn_show.click()  # "Mostrar na tela": destaca Cancelar e o gesto se reorienta
        pump(2600)
        win.help_panel.close_panel()  # o braço desce
        pump(900)
        glide([(300, 300)], 0.9, hold=0.8)
    else:
        res = {}

        def cpu() -> float:
            r = resource.getrusage(resource.RUSAGE_SELF)
            return r.ru_utime + r.ru_stime

        def sample(label: str, seconds: float, moving: bool) -> None:
            f0, c0, t0 = o.frames, cpu(), time.monotonic()
            i = 0
            while time.monotonic() - t0 < seconds:
                if moving:
                    a = i / 40
                    QCursor.setPos(round(640 + 400 * math.cos(a)), round(400 + 260 * math.sin(a)))
                    i += 1
                pump(16)
            dt = time.monotonic() - t0
            res[label] = {"cpu_pct": round(100 * (cpu() - c0) / dt, 2), "fps_orak": round((o.frames - f0) / dt, 1),
                          "seconds": round(dt, 1)}

        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        QCursor.setPos(640, 400)
        pump(1500)
        sample("ligado_repouso", 10, False)
        sample("ligado_cursor_em_movimento", 10, True)
        win.apply_ui(orak_reduced_motion=True)
        pump(1500)
        sample("movimento_reduzido_repouso", 10, False)
        win.apply_ui(orak_reduced_motion=False, orak_enabled=False)
        pump(1500)
        sample("desligado_repouso", 10, False)
        sample("desligado_cursor_em_movimento", 10, True)
        win.apply_ui(orak_enabled=True)
        res["rss_pico_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
        res["rss_apos_inicio_mib"] = round(rss_kb / 1024, 1)
        res["nota"] = ("Processo único, CPU em % de um núcleo (getrusage). Xvfb, sem GPU; a avaliação do LAB "
                       "pode estar rodando em paralelo e afeta o valor absoluto, não a comparação ligado/desligado.")
        Path(info_path).write_text(json.dumps(res, indent=2, ensure_ascii=False))
    win.close()


# ---------------------------------------------------------------------------------------------- orquestração
def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
        return 0
    mode, out = sys.argv[1], Path(sys.argv[2]).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    disp = ":97"
    xvfb = subprocess.Popen(["Xvfb", disp, "-screen", "0", f"{SCREEN[0]}x{SCREEN[1]}x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    env = dict(os.environ, DISPLAY=disp, QT_QPA_PLATFORM="xcb", QT_SCALE_FACTOR="1",
               PYTHONPATH=str(ROOT / "src"))
    tmp = Path(tempfile.mkdtemp(prefix="orak-vid-"))
    info = tmp / "info.json"
    try:
        if mode == "measure":
            subprocess.run([sys.executable, __file__, "--child", "measure", str(out)], env=env, check=True,
                           timeout=300)
            print(out.read_text())
            return 0
        kid = subprocess.Popen([sys.executable, __file__, "--child", "video", str(info)], env=env)
        for _ in range(200):
            if info.exists():
                break
            time.sleep(0.1)
        geo = json.loads(info.read_text())
        raw = tmp / "raw.mkv"
        ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "1",
                               "-framerate", "30", "-video_size", f"{WIN[0]}x{WIN[1]}", "-i", f"{disp}+0,0",
                               "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", str(raw)],
                              env=env, stdin=subprocess.PIPE)
        time.sleep(0.8)
        Path(str(info) + ".go").touch()
        kid.wait(timeout=240)
        ff.communicate(b"q", timeout=30)
        x, y, w, h = geo["orak"]
        side = max(w, h) + 40
        cx, cy = max(0, x + w // 2 - side // 2), max(0, min(WIN[1] - side, y + h // 2 - side // 2))
        cx = min(cx, WIN[0] - side)
        flt = (f"[0:v]split[a][b];[b]crop={side}:{side}:{cx}:{cy},scale=800:800:flags=lanczos,"
               f"pad=800:800[z];[a][z]hstack=inputs=2,format=yuv420p")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-filter_complex", flt,
                        "-c:v", "libx264", "-crf", "20", "-preset", "slow", "-movflags", "+faststart", str(out)],
                       check=True)
        print("vídeo:", out, "orak:", geo["orak"])
        return 0
    finally:
        xvfb.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
