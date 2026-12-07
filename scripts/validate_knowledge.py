"""Validação da base de conhecimento com documentos reais e o modelo de embedding real (M-0003).

Indexa um diretório de documentos (PDF, DOCX, XLSX, CSV, MD, logs, código), executa perguntas com a localização
esperada da resposta e mede acerto em 4 (o trecho esperado está entre os 4 recuperados) para a busca lexical e
para a híbrida (lexical + semântica). As perguntas foram escritas por quem conhece os documentos: o resultado
indica funcionamento, não qualidade geral.

Uso: ORAKION_LLAMA_SERVER=... python scripts/validate_knowledge.py <corpus> <home> <embedding.gguf> <saida.json>
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

# (pergunta, documento esperado (substring do título), padrão esperado no trecho, tipo)
QUESTIONS = [
    ("Como compilar o llama.cpp só para CPU?", "build.md", r"(?i)cmake -B build", "literal"),
    ("Quais opções permitem usar a placa de vídeo da NVIDIA?", "build.md", r"(?i)cuda", "paráfrase"),
    ("Como indicar o arquivo do projetor multimodal ao servidor?", "multimodal.md", r"--mmproj", "literal"),
    ("Como evitar que o projetor de imagem vá para a GPU?", "multimodal.md", r"no-mmproj-offload", "paráfrase"),
    ("Qual flag do servidor habilita chamadas de ferramentas?", "function-calling.md", r"--jinja", "literal"),
    ("Como rodar o servidor dentro de um contêiner?", "docker.md", r"(?i)docker run", "paráfrase"),
    ("Qual a taxa de aprovação do gpt-oss no esforço baixo?", "resultados-lab", r"effort-low", "literal"),
    ("O que acontece quando o raciocínio estoura o orçamento?", "adr-0012", r"(?i)segunda\s+passada", "paráfrase"),
    ("Qual é o tempo máximo de raciocínio no modo Profundo?", "adr-0012", r"600", "literal"),
    ("Autorização experimental é a mesma coisa que homologação?", "adr-0011", r"(?i)homolog", "paráfrase"),
    ("Quantas threads o motor usou ao carregar o modelo?", "llama-server.log", r"n_threads = 4", "literal"),
    ("Como a memória detecta uma contradição?", "store.py", r"(?i)_conflicts|contradi", "paráfrase"),
    ("Who wrote the USENIX example paper?", "usenix-example.pdf", r"Nikander", "literal"),
    ("Qual modelo ficou restrito ao laboratório?", "elevacao", r"(?i)14B", "literal"),
]


def main() -> int:
    corpus, home, emb_path, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    home.mkdir(parents=True, exist_ok=True)
    from orakion.app import create_app_context
    from orakion.storage.db import LOCAL_USER_ID as U

    ctx = create_app_context(home)
    try:
        if ctx.catalog.embedding_model() is None:
            ctx.catalog.import_file(emb_path, license="Apache-2.0", source="validação", copy=False,
                                    roles=["embedding"])
        t0 = time.perf_counter()
        rep = ctx.knowledge.ingest_directory(U, corpus)
        t_ingest = time.perf_counter() - t0
        t1 = time.perf_counter()
        emb = ctx.knowledge.embed_pending(U)
        t_embed = time.perf_counter() - t1
        status = ctx.knowledge.status(U)
        rows = []
        for q, doc, pat, kind in QUESTIONS:
            res = {}
            for mode in ("lexical", "hibrida"):
                t = time.perf_counter()
                hits = ctx.knowledge.retrieve(U, q, k=4, semantic=(mode == "hibrida"))
                dt = time.perf_counter() - t
                pos = next((i + 1 for i, h in enumerate(hits) if doc in h.title and re.search(pat, h.content)), None)
                res[mode] = {"hit": pos is not None, "rank": pos, "ms": round(dt * 1000, 1),
                             "top": [f"{h.title} › {h.heading} ({h.method})" for h in hits]}
            rows.append({"question": q, "expected": doc, "kind": kind, **res})
        summary = {m: sum(r[m]["hit"] for r in rows) for m in ("lexical", "hibrida")}
        by_kind = {k: {m: sum(r[m]["hit"] for r in rows if r["kind"] == k) for m in ("lexical", "hibrida")}
                   | {"total": sum(1 for r in rows if r["kind"] == k)} for k in ("literal", "paráfrase")}
        result = {"corpus": [x["file"] for x in rep["indexed"]], "failed": rep["failed"],
                  "ingest_s": round(t_ingest, 1),
                  "embed": emb, "embed_s": round(t_embed, 1), "status": status, "total": len(rows),
                  "hits_at_4": summary, "by_kind": by_kind, "questions": rows}
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: result[k] for k in ("ingest_s", "embed_s", "status", "hits_at_4", "by_kind", "failed")},
                         ensure_ascii=False, indent=1))
    finally:
        ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
