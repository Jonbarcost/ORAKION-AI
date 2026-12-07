# Changelog

## [0.2.0.dev0] — 2026-12-07 (experimental, não homologado)
### Mudado
- Direcionamento Professional (ADR-0006): Qwen2.5-1.5B passa a referência de engenharia, Lite e contingência.
- Roteador reescrito: qualidade medida no LAB × viabilidade de memória, decisão explicada (evento `route`).
- Modos com orçamentos separados para respostas com raciocínio.
### Adicionado
- Manifesto v2, planejador CPU/GPU/híbrido, pool de modelos (LRU, RAM/VRAM), classificador de tarefas
  (ADR-0007); `orakion models plan|profile|attach-eval|decide`, `orakion route`.
- Motor: raciocínio (`reasoning_content`), `chat_template_kwargs`, `reasoning_effort`, chamadas de ferramenta,
  argumentos extras por plano (`-ngl`, `--n-cpu-moe`, KV quantizado, `--mmproj`).
- Aprovação de modelo bloqueada sem relatórios LAB dev+holdout do mesmo SHA-256.
- F3 (ADR-0008): memória persistente auditada, base documental local com FTS5, citações verificadas;
  API `/v1/memory` e `/v1/knowledge` (antes 501), CLI `memory`/`docs`, fontes no ORAKION COMMAND.
- ORAKION LAB v1 (85 cenários autorais, dev/holdout, segurança de ferramentas, Wilson IC95, p50/p95, pico de
  RSS), v2 paramétrico (360, gabarito calculado), reavaliação de respostas armazenadas (avaliadores 1.1).
- Manifestos de 11 modelos e procedimento de instalação/avaliação (`docs/procedures/`).
### Removido
- `scripts/lab_run.py` (substituído por `scripts/lab_eval.py`).

## [0.1.0.dev0] — 2026-12-07 (experimental, não homologado)
### Adicionado
- F0: estrutura do repositório, ADRs 0001–0005, CI (lint + testes), `requirements.lock` com hashes,
  inventário de hardware da estação de desenvolvimento, modelo de ameaças, inventário de licenças.
- F1 (primeira fatia vertical): Core com tarefas/estados/orçamentos/cancelamento; adaptador llama.cpp em
  processo isolado com supervisão; catálogo de modelos com SHA-256 e metadados GGUF; roteador com fallback
  por memória; SQLite com migrações, backup e FTS5; política offline e auditoria encadeada; CLI;
  desktop ORAKION COMMAND (PySide6); gateway FastAPI local com OpenAPI versionado.
- LAB: cenários `smoke-v0` (12) e executor com registro de parâmetros e resultados brutos.
