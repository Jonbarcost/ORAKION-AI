"""Mede o modelo principal (gpt-oss-20b) com outros programas ocupando memória (M-0003, item 04).

Simula a máquina-alvo (Windows ~16 GB sem GPU) com um processo que reserva N GiB de memória anônima (não
paginável, como programas abertos). Para cada N: inicia o llama-server com o modelo mapeado (mmap, padrão do
motor), pede uma resposta curta e registra carga, tempo até o 1º token, tok/s, RSS máximo e faltas de página
maiores (leitura do disco). Prova operacional em Linux (container de 4 vCPU/15,7 GiB) — não é medição em Windows.

Uso: python scripts/measure_memory_pressure.py MODELO.gguf SAIDA.json --pressure 0 4 7
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import socket
import subprocess
import time
from pathlib import Path

import httpx

PROMPT = "Explique em três frases o que é um backup incremental."


def hold(gib: float, ready, stop) -> None:
    import numpy as np

    blocks = [np.ones(int(256 * 2**20 // 8), dtype=np.float64) for _ in range(int(gib * 4))]  # 256 MiB cada
    ready.set()
    stop.wait()
    del blocks


def mem() -> dict:
    d = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":")
        d[k] = int(v.split()[0]) / 2**20
    return {"total_gib": round(d["MemTotal"], 2), "available_gib": round(d["MemAvailable"], 2)}


def proc_stats(pid: int) -> dict:
    st = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    kv = {x.split(":")[0]: int(x.split()[1]) / 2**20 for x in Path(f"/proc/{pid}/status").read_text().splitlines()
          if x.startswith(("VmHWM", "RssAnon", "RssFile"))}
    return {"rss_peak_gib": round(kv["VmHWM"], 2), "rss_anon_gib": round(kv["RssAnon"], 2),
            "rss_file_gib": round(kv["RssFile"], 2), "major_page_faults": int(st[9])}


def run(binary: str, model: str, threads: int, extra: list[str]) -> dict:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    t0 = time.monotonic()
    p = subprocess.Popen([binary, "-m", model, "-c", "4096", "-t", str(threads), "--host", "127.0.0.1", "--port",
                          str(port), "--no-webui", "--offline", "-np", "1", *extra],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while time.monotonic() - t0 < 900:
            if p.poll() is not None:
                return {"error": f"motor encerrou (código {p.returncode})"}
            try:
                if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            return {"error": "motor não ficou pronto em 900 s"}
        load_s = time.monotonic() - t0
        t1 = time.monotonic()
        r = httpx.post(f"http://127.0.0.1:{port}/v1/chat/completions", timeout=1200, json={
            "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 160,
            "chat_template_kwargs": {"reasoning_effort": "low"}})
        total_s = time.monotonic() - t1
        j = r.json()
        tm = j.get("timings", {})
        return {"load_s": round(load_s, 1), "request_s": round(total_s, 1),
                "prompt_ms": round(tm.get("prompt_ms", 0)), "tokens": tm.get("predicted_n"),
                "tok_s": round(tm.get("predicted_per_second", 0), 2), **proc_stats(p.pid),
                "finish": j["choices"][0].get("finish_reason")}
    finally:
        p.terminate()
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--pressure", type=float, nargs="+", default=[0, 4, 7])
    ap.add_argument("--binary", default=os.environ.get("ORAKION_LLAMA_SERVER", "llama-server"))
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--extra", default="", help="argumentos extras do llama-server (ex.: --no-repack)")
    a = ap.parse_args()
    results = []
    for gib in a.pressure:
        ready, stop = mp.Event(), mp.Event()
        h = mp.Process(target=hold, args=(gib, ready, stop)) if gib else None
        if h:
            h.start()
            ready.wait(300)
        before = mem()
        print(f"pressão {gib} GiB — memória disponível {before['available_gib']} GiB", flush=True)
        res = {"pressure_gib": gib, "engine_args": a.extra, "mem_before": before,
               **run(a.binary, a.model, a.threads, a.extra.split())}
        # o OOM do sistema pode matar o processo de pressão em vez do motor: sem ele, a medição não vale
        res["pressure_process_alive"] = bool(h.is_alive()) if h else None
        print(res, flush=True)
        results.append(res)
        save(a, results)  # grava a cada cenário: uma interrupção não perde o que já foi medido
        if h:
            stop.set()
            h.join(60)
        time.sleep(3)


def save(a, results: list) -> None:
    Path(a.out).write_text(json.dumps({"model": Path(a.model).name, "threads": a.threads, "prompt": PROMPT,
                                       "host": "container Linux 4 vCPU / 15,7 GiB, sem GPU, sem swap",
                                       "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
