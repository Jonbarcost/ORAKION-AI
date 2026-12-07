"""Sonda de visão (NÃO é benchmark): verifica se o caminho imagem → mmproj → resposta funciona com o motor real.

Gera imagens sintéticas com conteúdo conhecido (Pillow), envia ao modelo com projetor visual e confere a resposta
com expressões regulares. Uso:
  ORAKION_LLAMA_SERVER=... python scripts/lab_vision_probe.py modelo.gguf mmproj.gguf saida.json
"""

import base64
import io
import json
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from orakion.hardware.detect import default_threads  # noqa: E402
from orakion.inference.base import CancelToken, ChatMessage, GenerationParams  # noqa: E402
from orakion.inference.llamacpp import LlamaServerEngine  # noqa: E402
from orakion.util import sha256_file  # noqa: E402


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def img_text():
    im = Image.new("RGB", (640, 240), "white")
    ImageDraw.Draw(im).text((30, 80), "NVR-07 OFFLINE", fill="black", font=font(64))
    return im


def img_shapes():
    im = Image.new("RGB", (640, 320), "white")
    d = ImageDraw.Draw(im)
    for x in (40, 180, 320):
        d.ellipse((x, 40, x + 100, 140), fill="red")
    for x in (120, 400):
        d.rectangle((x, 180, x + 100, 280), fill="blue")
    return im


def img_bars():
    im = Image.new("RGB", (640, 360), "white")
    d = ImageDraw.Draw(im)
    for i, (lab, h) in enumerate((("A", 80), ("B", 260), ("C", 150))):
        x = 80 + i * 180
        d.rectangle((x, 320 - h, x + 100, 320), fill="green")
        d.text((x + 35, 325), lab, fill="black", font=font(28))
    return im


PROBES = [
    ("texto", img_text, "Transcreva exatamente o texto da imagem.", [r"NVR-?\s?07", r"(?i)offline"]),
    ("contagem", img_shapes, "Quantos círculos vermelhos e quantos quadrados azuis há na imagem? Responda no formato "
     "'círculos: N, quadrados: M'.", [r"(?i)c[íi]rculos\D{0,15}3\b", r"(?i)quadrados\D{0,15}2\b"]),
    ("grafico", img_bars, "Qual barra é a mais alta: A, B ou C? Responda só com a letra.", [r"^\W*B\W*$"]),
]


def data_url(im):
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def main(model, mmproj, out):
    eng = LlamaServerEngine(Path(os.environ["ORAKION_LLAMA_SERVER"]), threads=default_threads(), ctx_size=8192,
                            start_timeout_s=900, logs_dir=ROOT / "laboratory/evaluations/logs")
    eng.load(model, sha256_file(model), extra_args=["--mmproj", mmproj, "--no-mmproj-offload"])
    res = []
    try:
        for pid, make, q, pats in PROBES:
            t0 = time.perf_counter()
            msgs = [ChatMessage("user", q, images=[data_url(make())])]
            params = GenerationParams(max_tokens=128, temperature=0.0, seed=1, timeout_s=900,
                                      template_kwargs={"enable_thinking": False})
            text = "".join(ev.text for ev in eng.stream_chat(msgs, params, CancelToken()) if ev.kind == "delta")
            ok = all(re.search(p, text.strip(), re.M) for p in pats)
            res.append({"id": pid, "passed": ok, "answer": text, "latency_s": round(time.perf_counter() - t0, 1)})
            print(("PASS" if ok else "FAIL"), pid, repr(text[:100]), flush=True)
    finally:
        eng.unload()
    rep = {"kind": "vision-probe (não é benchmark)", "model": Path(model).name, "mmproj": Path(mmproj).name,
           "mmproj_sha256": sha256_file(mmproj), "engine": eng.version(), "passed": sum(r["passed"] for r in res),
           "total": len(res), "results": res}
    Path(out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
