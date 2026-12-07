"""Vídeo real da M-0003: conversa com inferência local (streaming), documento citado, memória e ORAK.

A aplicação real roda num servidor X virtual (Xvfb); a gravação é ffmpeg x11grab. As respostas vêm do motor
llama.cpp com o modelo Qwen2.5-1.5B do pacote (Lite; escolhido porque gera rápido neste container de 4 vCPU).
O roteiro (digitar, clicar, trocar de página) é código de demonstração, não do produto.

Uso: python scripts/m0003_demo_video.py SAIDA.mp4 --pack DIR --embedding GGUF --doc ARQUIVO.pdf
Requer: Xvfb, ffmpeg, PySide6, ORAKION_LLAMA_SERVER.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = (1280, 800)


def child(a, flag: Path) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QCursor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from orakion.app import create_app_context
    from orakion.command import brand
    from orakion.command.app import STYLE, MainWindow
    from orakion.storage.db import LOCAL_USER_ID

    app = QApplication([])
    app.setStyleSheet(STYLE)
    app.setWindowIcon(brand.app_icon())
    home = Path(tempfile.mkdtemp(prefix="orakion-video-"))
    ctx = create_app_context(home)
    pack = Path(a.pack)
    idx = json.loads((pack / "pack.json").read_text(encoding="utf-8"))
    lite = next(m for m in idx["models"] if "1.5b" in m["file"].lower())
    man = json.loads((pack / lite["manifest"]).read_text(encoding="utf-8"))
    m = ctx.catalog.import_file(pack / lite["file"], license=man["license"], source=man["source"],
                                name=man["name"], expected_sha256=lite["sha256"], copy=False,
                                roles=man.get("roles"), tier=man.get("tier"))
    ctx.catalog.apply_versioned_manifest(m.id, man)
    eman = json.loads((ROOT / "models/manifests/qwen3-embedding-0.6b-q8_0.json").read_text(encoding="utf-8"))
    ctx.catalog.import_file(Path(a.embedding), license=eman["license"], source=eman["source"], name=eman["name"],
                            copy=False, roles=eman.get("roles"), tier=eman.get("tier"))
    ctx.close()
    ctx = create_app_context(home)
    ctx.knowledge.ingest_file(LOCAL_USER_ID, a.doc)
    ctx.memory.teach(LOCAL_USER_ID, "Prefiro respostas objetivas, em tópicos.", kind="preference")

    win = MainWindow(ctx)
    win.move(0, 0)
    win.resize(*WIN)
    win.show()
    win.activateWindow()

    def pump(ms: int) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    def glide(w, x=None, y=None, steps=40):
        p = w.mapToGlobal(QPoint(w.width() // 2 if x is None else x, w.height() // 2 if y is None else y))
        c = QCursor.pos()
        for i in range(1, steps + 1):
            k = i / steps
            QCursor.setPos(round(c.x() + (p.x() - c.x()) * k), round(c.y() + (p.y() - c.y()) * k))
            pump(12)

    def type_(text: str):
        glide(chat.input)
        QTest.mouseClick(chat.input, Qt.MouseButton.LeftButton)
        for ch in text:  # QTest.keyClicks não aceita acentos: insere caractere a caractere, no ritmo de digitação
            chat.input.insertPlainText(ch)
            pump(28)

    def ask(text: str):
        type_(text)
        pump(400)
        glide(chat.send_btn)
        QTest.mouseClick(chat.send_btn, Qt.MouseButton.LeftButton)
        t = time.monotonic()
        while chat.token is not None and time.monotonic() - t < 240:
            pump(50)
        pump(2200)

    pump(800)
    flag.write_text("ready")
    while not Path(str(flag) + ".go").exists():
        pump(50)
    chat = win.chat_page
    chat.mode.setCurrentIndex(max(0, chat.mode.findData("instantaneo")))
    pump(1500)
    ask("Escreva uma função Python que calcule a média de uma lista, com exemplo.")
    ask("Lembre que o servidor de arquivos do escritório se chama ARQ-01.")
    ask("Segundo o documento ADR-0012, qual é o tempo máximo de raciocínio do modo equilibrado? Cite a fonte.")
    for key in ("knowledge", "memory"):
        win.show_page(key)
        pump(2500)
    win.knowledge_page.search.setText("reserva para a resposta")
    win.show_page("knowledge")
    win.knowledge_page.run_search()
    pump(2500)
    win.show_page("chat")
    pump(600)
    glide(win.orak)
    QTest.mouseClick(win.orak, Qt.MouseButton.LeftButton)
    pump(3500)
    win.help_panel.close_panel()
    pump(1500)
    win.close()
    ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?")
    ap.add_argument("--pack")
    ap.add_argument("--embedding")
    ap.add_argument("--doc")
    ap.add_argument("--child")
    a = ap.parse_args()
    if a.child:
        child(a, Path(a.child))
        return 0
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    disp = ":96"
    xvfb = subprocess.Popen(["Xvfb", disp, "-screen", "0", f"{WIN[0]}x{WIN[1]}x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    env = dict(os.environ, DISPLAY=disp, QT_QPA_PLATFORM="xcb", QT_SCALE_FACTOR="1", PYTHONPATH=str(ROOT / "src"))
    tmp = Path(tempfile.mkdtemp(prefix="m3-vid-"))
    flag = tmp / "flag"
    try:
        kid = subprocess.Popen([sys.executable, __file__, "--child", str(flag), "--pack", a.pack, "--embedding",
                                a.embedding, "--doc", a.doc], env=env)
        for _ in range(1200):
            if flag.exists() or kid.poll() is not None:
                break
            time.sleep(0.25)
        raw = tmp / "raw.mkv"
        ff = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "1",
                               "-framerate", "25", "-video_size", f"{WIN[0]}x{WIN[1]}", "-i", f"{disp}+0,0",
                               "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", str(raw)],
                              env=env, stdin=subprocess.PIPE)
        time.sleep(0.8)
        Path(str(flag) + ".go").touch()
        kid.wait(timeout=1200)
        ff.communicate(b"q", timeout=60)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-vf", "format=yuv420p", "-c:v",
                        "libx264", "-crf", "24", "-preset", "slow", "-movflags", "+faststart", str(out)], check=True)
        print("vídeo:", out)
        return 0
    finally:
        xvfb.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
