# ADR-0004 — Layout do Repositório

- **Status:** Aceito
- **Data:** 2026-12-07

A especificação propõe diretórios de topo (`core/`, `inference/`, …) e permite "estrutura equivalente se
tecnicamente superior". Adotamos layout `src/` com um único pacote Python `orakion`, evitando nomes de
pacotes de topo genéricos (`core`, `memory`) que colidem no `sys.path` e quebram empacotamento.

| Módulo da especificação | Local |
|---|---|
| CORE / REASONING (F1: tarefas, modos, orquestração) | `src/orakion/core/` |
| INFERENCE | `src/orakion/inference/` |
| MODEL MANAGER | `src/orakion/model_manager/` + `models/manifests/` |
| GUARDIAN | `src/orakion/guardian/` |
| COMMAND (desktop) | `src/orakion/command/` |
| CLI / gateway (apps) | `src/orakion/cli/`, `src/orakion/gateway/` |
| HEALTH | `src/orakion/health/` |
| HARDWARE | `src/orakion/hardware/` |
| storage/migrations | `src/orakion/storage/migrations/` |
| tests/{unit,integration,contract,security,offline} | `tests/` |
| laboratory | `laboratory/` |

Módulos ainda não implementados (MEMORY, KNOWLEDGE, AGENTS, EXECUTION, PERCEPTION, VOICE, CREATIVE,
WORKSPACE, AUTOMATION, LEARNING, CONNECT, RECOVERY completo) **não** têm diretórios vazios: serão criados
com código e testes na fase correspondente (não declarar roadmap realizado por stubs).
