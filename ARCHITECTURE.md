# Arquitetura — ORAKION AI

Referência: aplicativo desktop/CLI → gateway local e Guardian → Core e orquestrador → contexto, memória e
conhecimento → roteador de modelos → inferência e ferramentas autorizadas → verificação → resposta e evidências.

## Estado Atual (0.2.0.dev0)

```
 ┌──────────────┐  ┌────────────┐  ┌──────────────────────────┐
 │ COMMAND (Qt) │  │ CLI        │  │ Gateway FastAPI (loopback│
 │ QThread      │  │ thread +   │  │ token, Host check, SSE)  │
 └──────┬───────┘  └─────┬──────┘  └────────────┬─────────────┘
        └────────────────┼──────────────────────┘
                         ▼   (in-process, injeção de dependências: orakion/app.py)
 ┌──────────────────────────────────────────────────────────────────────┐
 │ CORE: ChatService — modos, orçamento, fila, cancelamento, estados    │
 │  ├ Classificador (tipo, complexidade, raciocínio) — determinístico   │
 │  ├ Contexto: histórico + Memória (escopos) + RAG (trechos delimitados)│
 │  └ Verificação de citações (independente do modelo gerador)          │
 ├───────────────┬──────────────────────────┬───────────────────────────┤
 │ MODEL MANAGER │ ROTEADOR + PLANEJADOR     │ GUARDIAN                  │
 │ manifesto v2, │ qualidade LAB × memória;  │ egress loopback-only,     │
 │ SHA-256, GGUF,│ CPU/GPU/híbrido, KV,      │ auditoria encadeada,      │
 │ avaliação e   │ contexto; explica decisão │ redação/recusa de segredos│
 │ decisão humana│                           │                           │
 ├───────────────┴──────────────────────────┴───────────────────────────┤
 │ POOL DE MODELOS: N motores residentes, LRU de ociosos, RAM/VRAM      │
 ├──────────────────────────────────────────────────────────────────────┤
 │ STORAGE: SQLite WAL + FTS5 (mensagens, memórias, fragmentos), migr.  │
 └──────────────────────────────┬───────────────────────────────────────┘
                                │ HTTP loopback + chave aleatória (um processo por modelo)
                                ▼
                 ┌─────────────────────────────┐
                 │ llama-server (processo      │  supervisão: queda detectada,
                 │ isolado, --offline, sem curl)│  reinício sob demanda, circuit breaker
                 └─────────────────────────────┘

 ORAKION LAB (fora do produto): cenários v1/v2 → scripts/lab_eval.py (namespace sem rede) → relatórios
 → orakion models attach-eval → roteador usa a qualidade medida por categoria.
```

Detalhes: [ADR-0007](docs/adr/0007-arquitetura-multimodelos.md) (multimodelos) e
[ADR-0008](docs/adr/0008-memoria-e-rag-local.md) (memória e RAG).

## Princípios Aplicados
- Monólito modular; inferência em processo separado (falha do motor não derruba a aplicação).
- Contratos tipados: `ChatEngine` (Protocol), `ModelManifest` (Pydantic), OpenAPI versionado e testado.
- Core não importa integrações; o motor é injetado. Duplas de teste existem **somente** em `tests/`.
- Planos: controle (Core/Guardian/estado) separado de dados (SQLite) e de execução (processo do motor).
- Nunca confirmar sem evidência: a resposta só é `succeeded` após persistência com ID, modelo (SHA-256),
  versão do motor e métricas.

## Concorrência e Cancelamento
- Um slot de geração por motor (`-np 1`); o Core serializa gerações (CPU compartilhada) com fila cancelável;
  o pool mantém até N modelos carregados para evitar recarga entre tarefas de tipos diferentes.
- Cancelamento cooperativo (`CancelToken`): fecha a conexão de streaming → o servidor aborta a geração.
  Medido: < 2 s do pedido ao estado `cancelled` (teste de integração real).
- Orçamento de tempo por modo (timer) → `ORK_BUDGET_EXCEEDED` com parcial preservado como `failed`.

## Evolução Planejada
Ver [ROADMAP.md](ROADMAP.md). Serviços distribuídos só quando métricas justificarem (F7+).
