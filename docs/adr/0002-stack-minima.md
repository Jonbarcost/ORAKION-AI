# ADR-0002 — Stack Mínima da F0/F1

- **Status:** Aceito
- **Data:** 2026-12-07

## Decisão
| Camada | Escolha | Versão fixada | Licença |
|---|---|---|---|
| Orquestração | Python | 3.11+ (testado 3.13.18) | PSF |
| Desktop | Qt 6 / PySide6 | 6.8.1 | LGPLv3 (uso por ligação dinâmica; ver docs/LICENSES.md) |
| Gateway local | FastAPI + Uvicorn | 0.165.2 / 0.54.0 | MIT / BSD-3 |
| Contratos | Pydantic | 2.13.5 | MIT |
| Inferência | llama.cpp (`llama-server`, processo isolado) | tag b13046, commit 90cbf22 | MIT |
| Metadados GGUF | gguf-py | 0.19.0 | MIT |
| Persistência | SQLite (WAL) + FTS5 | da stdlib | Domínio público |
| Telemetria de hardware | psutil | 7.2.2 | BSD-3 |
| Testes / lint | pytest / ruff | 9.1.1 / 0.17.6 | MIT |

Monólito modular; processos isolados para inferência. Sem microserviços. Dependências de execução fixadas
com hashes em `requirements.lock`.

## Alternativas consideradas
- `llama-cpp-python` (in-process): descartado na F1 — falha do motor derrubaria a aplicação; o processo
  separado permite isolamento, supervisão, timeouts e cancelamento por desconexão.
- Ollama: adiciona daemon/serviço próprio e registro remoto; mantido como adaptador futuro opcional.
- Electron/web: viola "sem necessidade de abrir navegador" e aumenta superfície; PySide6 é nativo.

## Riscos
- PySide6 sob LGPL: distribuir sem modificar a biblioteca e permitir substituição (wheels separadas). Revisão
  jurídica antes da F9.
