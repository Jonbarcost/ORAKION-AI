"""Capturas REAIS da interface M-0003: conversa com inferência local de verdade, memória, conhecimento e primeira
execução.

Diferente de scripts/orak_capture.py (integração simulada), aqui as respostas vêm do motor llama.cpp com um modelo
real, os documentos são lidos e indexados de verdade (com embeddings locais) e a primeira execução roda as etapas
reais. Usa um ORAKION_HOME temporário; nada fora dele é alterado.

Uso: python scripts/m0003_capture.py SAIDA --pack DIR_PACOTE --embedding GGUF --corpus DIR [--scale 2]
O modelo de conversa é o Qwen2.5-1.5B do pacote (Lite; o hash de 1 GB é rápido). Isso é declarado no relatório.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--pack", required=True)
ap.add_argument("--embedding", required=True)
ap.add_argument("--corpus", required=True)
ap.add_argument("--scale", default="2")
args = ap.parse_args()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = args.scale
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from orakion.app import create_app_context  # noqa: E402
from orakion.command import brand  # noqa: E402
from orakion.command.app import STYLE, MainWindow  # noqa: E402
from orakion.storage.db import LOCAL_USER_ID  # noqa: E402

out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
pack = Path(args.pack)
home = Path(tempfile.mkdtemp(prefix="orakion-cap-"))
app = QApplication.instance() or QApplication([])
app.setStyleSheet(STYLE)
app.setWindowIcon(brand.app_icon())
log: dict = {"home": str(home), "steps": []}


def pump(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def note(msg: str, **kw) -> None:
    print(msg, kw or "", flush=True)
    log["steps"].append({"msg": msg, **kw})


ctx = create_app_context(home)
idx = json.loads((pack / "pack.json").read_text(encoding="utf-8"))
lite = next(m for m in idx["models"] if "1.5b" in m["file"].lower())
man = json.loads((pack / lite["manifest"]).read_text(encoding="utf-8"))
t0 = time.monotonic()
m = ctx.catalog.import_file(pack / lite["file"], license=man["license"], source=man["source"], name=man["name"],
                            expected_sha256=lite["sha256"], copy=False, roles=man.get("roles"), tier=man.get("tier"))
ctx.catalog.apply_versioned_manifest(m.id, man)
eman = json.loads((Path(__file__).resolve().parents[1] / "models/manifests/qwen3-embedding-0.6b-q8_0.json")
                  .read_text(encoding="utf-8"))
ctx.catalog.import_file(Path(args.embedding), license=eman["license"], source=eman["source"], name=eman["name"],
                        copy=False, roles=eman.get("roles"), tier=eman.get("tier"))
note("modelos registrados", s=round(time.monotonic() - t0, 1))
ctx.close()
ctx = create_app_context(home)

corpus = Path(args.corpus)
t0 = time.monotonic()
for f in ("adr-0012.pdf", "adr-0011.docx", "resultados-lab.xlsx", "resultados-lab.csv"):
    if (corpus / f).is_file():
        ctx.knowledge.ingest_file(LOCAL_USER_ID, corpus / f)
if (corpus / "codigo").is_dir():
    ctx.knowledge.ingest_directory(LOCAL_USER_ID, corpus / "codigo")
note("documentos indexados", s=round(time.monotonic() - t0, 1), status=ctx.knowledge.status(LOCAL_USER_ID))
ctx.memory.teach(LOCAL_USER_ID, "Prefiro respostas objetivas, em tópicos.", kind="preference")
ctx.memory.teach(LOCAL_USER_ID, "O servidor de arquivos do escritório se chama ARQ-01.", kind="fact")
ctx.memory.record_experience(LOCAL_USER_ID, "Backup noturno falhava por falta de espaço",
                             "Rotacionar backups com mais de 14 dias", verified=False)

win = MainWindow(ctx)
win.resize(1280, 800)
win.show()
pump(800)


def shot(name: str) -> None:
    pump(400)
    win.grab().save(str(out / f"{name}.png"))
    note("captura", file=f"{name}.png")


shot("01-inicio")
chat = win.chat_page
chat.mode.setCurrentIndex(max(0, chat.mode.findData("instantaneo")))


def ask(text: str, limit_s: float = 300) -> dict:
    chat.input.setPlainText(text)
    t = time.monotonic()
    chat.send()
    while chat.token is not None and time.monotonic() - t < limit_s:
        pump(200)
    last = chat.messages[-1]
    note("resposta real", pergunta=text, s=round(time.monotonic() - t, 1), status=last.get("status"),
         chars=len(last.get("content") or ""), fontes=len(last.get("citations") or []))
    return last


ask("Escreva uma função Python que calcule a média de uma lista de números, com um exemplo de uso.")
shot("02-conversa-codigo")
ask("Segundo os documentos, qual é o tempo máximo de raciocínio do modo equilibrado?")
shot("03-conversa-fontes")

win.show_page("memory")
pump(300)
shot("04-memoria")
mp = win.memory_page
mp.status.setCurrentIndex(mp.status.findData("pending"))
mp.list.setCurrentRow(0)
shot("05-memoria-pendente")

win.show_page("knowledge")
kp = win.knowledge_page
kp.search.setText("reserva para a resposta")
kp.run_search()
shot("06-conhecimento")
ctx.close()

from orakion.command.firstrun_dialog import FirstRunDialog  # noqa: E402

dlg = FirstRunDialog(home)
dlg.resize(720, 520)
dlg.show()
t = time.monotonic()
while not (dlg.go.isVisible() or dlg.retry.isVisible()) and time.monotonic() - t < 600:
    pump(200)
pump(500)
dlg.grab().save(str(out / "07-primeira-execucao.png"))
note("primeira execução real", s=round(time.monotonic() - t, 1),
     steps=[(s["step"], s["status"]) for s in (dlg.result_data.steps if dlg.result_data else [])])
(out / "captura-m0003.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
