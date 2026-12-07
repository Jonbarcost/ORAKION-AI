# Arquitetura — ORAKION AI

Referência: aplicativo desktop/CLI → gateway local e Guardian → Core e orquestrador → contexto, memória e
conhecimento → roteador de modelos → inferência e ferramentas autorizadas → verificação → resposta e evidências.

## Estado Atual (0.1.0.dev0)

```
 ┌──────────────┐  ┌────────────┐  ┌──────────────────────────┐
 │ COMMAND (Qt) │  │ CLI        │  │ Gateway FastAPI (loopback│
 │ QThread      │  │ thread +   │  │ token, Host check, SSE)  │
 └──────┬───────┘  └─────┬──────┘  └────────────┬─────────────┘
        └────────────────┼──────────────────────┘
                         ▼   (in-process, injeção de dependências: orakion/app.py)
 ┌──────────────────────────────────────────────────────────────┐
 │ CORE: ChatService — modos, orçamento (tokens/tempo), fila,   │
 │ cancelamento, estados de tarefa, montagem de contexto         │
 ├───────────────┬──────────────────┬───────────────────────────┤
 │ MODEL MANAGER │ ROUTER           │ GUARDIAN                  │
 │ manifestos,   │ selecionado +    │ egress loopback-only,     │
 │ SHA-256, GGUF │ fallback memória │ auditoria encadeada,      │
 │               │                  │ redação de segredos, token│
 ├───────────────┴──────────────────┴───────────────────────────┤
 │ STORAGE: SQLite WAL + FTS5, migrações com backup e validação │
 └──────────────────────────────┬───────────────────────────────┘
                                │ HTTP loopback + chave aleatória
                                ▼
                 ┌─────────────────────────────┐
                 │ llama-server (processo      │  supervisão: queda detectada,
                 │ isolado, --offline, sem curl)│  reinício sob demanda, circuit breaker
                 └─────────────────────────────┘
```

## Princípios Aplicados
- Monólito modular; inferência em processo separado (falha do motor não derruba a aplicação).
- Contratos tipados: `ChatEngine` (Protocol), `ModelManifest` (Pydantic), OpenAPI versionado e testado.
- Core não importa integrações; o motor é injetado. Duplas de teste existem **somente** em `tests/`.
- Planos: controle (Core/Guardian/estado) separado de dados (SQLite) e de execução (processo do motor).
- Nunca confirmar sem evidência: a resposta só é `succeeded` após persistência com ID, modelo (SHA-256),
  versão do motor e métricas.

## Concorrência e Cancelamento
- Um slot de geração (`-np 1`); o Core serializa pedidos com fila cancelável.
- Cancelamento cooperativo (`CancelToken`): fecha a conexão de streaming → o servidor aborta a geração.
  Medido: < 2 s do pedido ao estado `cancelled` (teste de integração real).
- Orçamento de tempo por modo (timer) → `ORK_BUDGET_EXCEEDED` com parcial preservado como `failed`.

## Evolução Planejada
Ver [ROADMAP.md](ROADMAP.md). Serviços distribuídos só quando métricas justificarem (F7+).
