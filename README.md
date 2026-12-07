# ORAKION AI — Local Intelligence System

Plataforma de IA local, privada e offline, com identidade visual **ORAKION COMMAND**. Produto
independente do ORAKION VISION (integração apenas opcional, futura — ADR-0001).

> **Versão 0.1.0.dev0 — F0 + primeira fatia vertical da F1 (experimental).**
> Implementado: chat local com motor real (llama.cpp), streaming, cancelamento, histórico SQLite pesquisável,
> catálogo de modelos com verificação SHA-256, detecção de hardware, política offline, auditoria encadeada,
> CLI, desktop nativo (PySide6) e gateway HTTP local.
> **Não implementado ainda:** memória cognitiva, RAG, agentes, ferramentas, voz, visão, automações,
> conectores, instaladores EXE/DEB. A interface mostra esses itens como "Planejado".

## Fluxo implementado

```
Desktop/CLI/Gateway ─► Core (tarefa + modo + orçamento) ─► Roteador de modelo (fallback por memória)
   ─► llama-server (processo isolado, loopback, chave privada) ─► streaming ─► SQLite (mensagem + métricas
   + procedência) ─► estado terminal ─► auditoria encadeada
```

## Início Rápido (Linux)

```bash
pip install --require-hashes -r requirements.lock && pip install --no-deps -e .
bash scripts/build_llama_cpp.sh                  # compila o motor (commit fixado) em $ORAKION_HOME/runtime
orakion init
orakion hardware                                 # inventário e perfil proposto
orakion models import /caminho/qwen2.5-1.5b-instruct-q4_k_m.gguf \
    --manifest models/manifests/qwen2.5-1.5b-instruct-q4_k_m.json   # recusa se o SHA-256 divergir
orakion chat                                     # Ctrl+C cancela só a resposta em curso
orakion desktop                                  # ORAKION COMMAND
orakion doctor --deep && orakion audit verify
```

Outros comandos: `orakion ask`, `orakion sessions list|show|search|export|delete`, `orakion bench`,
`orakion models list|select|verify|remove|show`, `orakion serve` (gateway em 127.0.0.1, token em
`$ORAKION_HOME/secrets/gateway.token`). Contrato da API: `docs/api/openapi.json`.

Dados ficam em `$ORAKION_HOME` (padrão `~/.local/share/orakion-ai`; Windows `%LOCALAPPDATA%\OrakionAI`),
nunca no diretório de código.

## Modos Cognitivos

| Modo | Status | Parâmetros reais |
|---|---|---|
| Instantâneo | Implementado | 256 tokens, temp 0,3, 4 mensagens de contexto, 60 s |
| Equilibrado | Implementado | 768 tokens, temp 0,6, 12 mensagens, 180 s |
| Profundo | Implementado | 2048 tokens, temp 0,5, 24 mensagens, 600 s, instrução de análise estruturada |
| Especialista / Operacional / Auditoria | Planejado (F4) | recusados com `ORK_NOT_IMPLEMENTED` |

## Testes

```bash
pytest tests/unit tests/security tests/contract          # sem pesos (usam dupla de teste declarada)
ORAKION_LLAMA_SERVER=... ORAKION_TEST_MODEL=... pytest tests/integration   # motor e pesos reais
ORAKION_LLAMA_SERVER=... ORAKION_TEST_MODEL=... scripts/run_offline_tests.sh  # dentro de namespace sem rede
python scripts/lab_run.py laboratory/scenarios/smoke-v0.jsonl saida.json     # ORAKION LAB (smoke)
```

Documentação: [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY.md](SECURITY.md) · [ROADMAP.md](ROADMAP.md) ·
[AGENTS.md](AGENTS.md) · [CHANGELOG.md](CHANGELOG.md) · [ADRs](docs/adr/) ·
[Relatório da execução](docs/reports/2026-12-07-F0-F1-relatorio.md)
