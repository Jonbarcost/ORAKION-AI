# Changelog

## [0.2.0.dev0] — 2026-12-07 (experimental, não homologado)
### Mudado
- Roteador: a qualidade vem só de execuções dev completas; um subconjunto (por exemplo, só as falhas) não conta.
- Aprovação de modelo: exige dev e holdout **completos**.
- Atalhos Ctrl+Enter/Esc da conversa só valem com o foco nela (evita ambiguidade com o Esc do painel do ORAK).
- Direcionamento Professional (ADR-0006): Qwen2.5-1.5B passa a referência de engenharia, Lite e contingência.
- Roteador reescrito: qualidade medida no LAB × viabilidade de memória, decisão explicada (evento `route`).
- Modos com orçamentos separados para respostas com raciocínio.
### Corrigido
- Empacotamento: `orak_pose.json` e `extracao.json` incluídos no package-data.
### Adicionado
- Elevação Professional: avaliações reais no LAB (dev e holdout) de gpt-oss-20b, Qwen3.5-9B e Qwen3-14B,
  anexadas aos manifestos (`scripts/lab_attach_manifests.py`), sem nenhuma aprovação.
  - Inclui a reprodução das falhas do 1.5B, o raciocínio nas falhas do modo direto e a sonda de visão.
  - Relatório: `docs/reports/2026-12-07-elevacao-professional.md`.
- ORAK (ADR-0009): guia visual nativo do ORAKION COMMAND com a arte aprovada.
  - Olhos acompanham o cursor só por eventos Qt da própria janela.
  - Estados ligados aos eventos reais do Core.
  - Ajuda contextual verificada por página.
  - Recolher, movimento reduzido e ocultar.
  - Capturas, vídeo com cursor real em Xvfb e medição de CPU em `docs/reports/2026-12-07-orak.md`.
  - Aprovação visual do proprietário e validação no Windows pendentes.
- Logo oficial ORAKION (ADR-0010): vetorizado por medição a partir do PNG do proprietário (IoU ≥ 0,989), na
  barra lateral, como marca d'água da tela inicial e como ícone da janela; o marcador provisório foi removido.
- ORAK: gesto de apontar em GUIDING. A aba do manto da arte aprovada vira uma manga erguida (afim de
  triângulo) e aponta para o painel ou para o controle destacado.
- Interface: páginas Memória, Conhecimento e Configurações; tokens de tema ORAKION COMMAND (`command/theme.py`).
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
