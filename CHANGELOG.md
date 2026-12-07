# Changelog

## [0.1.0.dev0] — 2026-12-07 (experimental, não homologado)
### Adicionado
- F0: estrutura do repositório, ADRs 0001–0005, CI (lint + testes), `requirements.lock` com hashes,
  inventário de hardware da estação de desenvolvimento, modelo de ameaças, inventário de licenças.
- F1 (primeira fatia vertical): Core com tarefas/estados/orçamentos/cancelamento; adaptador llama.cpp em
  processo isolado com supervisão; catálogo de modelos com SHA-256 e metadados GGUF; roteador com fallback
  por memória; SQLite com migrações, backup e FTS5; política offline e auditoria encadeada; CLI;
  desktop ORAKION COMMAND (PySide6); gateway FastAPI local com OpenAPI versionado.
- LAB: cenários `smoke-v0` (12) e executor com registro de parâmetros e resultados brutos.
