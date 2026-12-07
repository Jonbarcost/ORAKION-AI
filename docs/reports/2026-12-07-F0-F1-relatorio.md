# Relatório de Execução — F0 + Primeira Fatia Vertical da F1

| Campo | Valor |
|---|---|
| Data/hora | 2026-12-07, ~13:14–13:50 UTC (relógio da estação) |
| Executor | Claude (Claude Code, sessão em nuvem) — atuou como implementador por indisponibilidade de outros agentes |
| Branch | `claude/new-session-lw4ev9` (repositório `ORAKION-AI`, que estava vazio, sem commits) |
| Commit | ver `git log` desta branch (o hash não é inserido aqui para não ficar desatualizado) |
| Versão | 0.1.0.dev0 (experimental, **não homologada**) |
| Objetivo | Seção 28, itens 1–7: inspecionar ambiente, ADRs, stack, F0 e fatia vertical F1 com motor real, testes offline, relatório |

## 1. Ambiente e Hardware (medido)
Detalhe completo: `docs/hardware/2026-12-07-estacao-cloud-dev.json`.

- Ubuntu 24.04.5 LTS, x86_64, Python 3.13.18, GCC 13.3, CMake.
- CPU Intel Xeon @ 2.10 GHz, 4 núcleos (AVX2, AVX-512F, AVX-512 VNNI, AMX). RAM 15,71 GiB. Disco ~57 GiB livres.
- **GPU: nenhuma.** Temperatura: sensores inacessíveis. Perfil proposto pelo sistema: Standard (16 GB nominais, sem GPU).
- Rede: GitHub e PyPI acessíveis; Hugging Face **bloqueado** inicialmente. Foi criado (com aprovação do usuário) um
  ambiente pessoal "ORAKION-AI Models" liberando apenas hosts do Hugging Face para baixar pesos na etapa de
  preparação (permitida pela seção 01). Nenhum outro host foi liberado.
- **Não verificado:** Windows, GPUs (CUDA/Vulkan), VM sem NIC, hardware físico, temperatura.

## 2. Decisões (ADRs)
- ADR-0001 Independência, identidade e integração opcional (VISION não acessado; ativos de marca ausentes → marcador provisório).
- ADR-0002 Stack mínima (Python, PySide6, FastAPI, llama.cpp em processo isolado, SQLite/FTS5).
- ADR-0003 Motor e modelo inicial (llama.cpp b13046 / Qwen2.5-1.5B-Instruct Q4_K_M, Apache-2.0).
- ADR-0004 Layout `src/orakion` (equivalente à estrutura proposta, sem diretórios vazios).
- ADR-0005 Persistência, estados de tarefa e auditoria encadeada.

## 3. Comandos Realmente Executados (principais)
```
git clone --depth 1 --branch b13046 https://github.com/ggml-org/llama.cpp   # commit 90cbf22
cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF ... && cmake --build build -j4 --target llama-server llama-cli
pip install PySide6==6.8.1 fastapi psutil gguf numpy httpx ruff
curl (HF, revisão 91cad51) -> qwen2.5-1.5b-instruct-q4_k_m.gguf ; sha256sum == x-linked-etag publicado
orakion init | hardware | models import --manifest ... | ask | bench | doctor --deep | audit verify
python scripts/desktop_smoke.py docs/reports/evidence/desktop-chat-f1.png
pytest tests/unit tests/security tests/contract
pytest tests/integration                              (motor e pesos reais)
scripts/run_offline_tests.sh                           (unshare -rn: namespace de rede só com loopback)
pip install --no-index --require-hashes -r requirements.lock   (dentro do namespace sem rede, venv limpo)
python scripts/lab_run.py laboratory/scenarios/smoke-v0.jsonl ...   (dentro do namespace sem rede)
ruff check src tests scripts
```
Observação: o build local do motor usou `GGML_NATIVE=ON` (otimizado para esta CPU); o script de distribuição
usa `GGML_NATIVE=OFF` por padrão para portabilidade — **o build portátil não foi medido**.

## 4. Testes e Resultados

| Suíte | Tipo | Resultado |
|---|---|---|
| `tests/unit` (45) | unitário; Core usa dupla de teste declarada (`ScriptedEngine`) | 45 pass / 0 fail |
| `tests/security` (20) | unitário/segurança (egress, token, Host, 501 honesto) | 20 pass / 0 fail |
| `tests/contract` (6, inclui OpenAPI versionado) | contrato do gateway | 6 pass / 0 fail |
| unit+security+contract | combinada | **71 pass / 0 fail / 0 skip** |
| `tests/integration` (9) | **prova operacional real** (llama.cpp + Qwen2.5 1.5B) | **9 pass / 0 fail** |
| `scripts/run_offline_tests.sh` | real, **namespace sem rota externa** | **11 pass / 0 fail** (2 offline + 9 motor real) |
| `pytest tests` (tudo, fora do namespace) | combinada | 80 pass / 1 skip (teste exclusivo do namespace) |
| Instalação offline de dependências | real, venv limpo, namespace sem rede, `--require-hashes` | sucesso (29 pacotes + wheel do produto) |
| Desktop (offscreen) | smoke real com motor | resposta completa (324 tokens), captura em `docs/reports/evidence/desktop-chat-f1.png` |
| `ruff` | lint/estática | sem erros |

Provas operacionais cobertas pelos testes reais: resposta factual verificável ("Brasília"), streaming incremental,
cancelamento real em < 2 s com parcial persistido e motor reutilizável, uso de contexto da sessão, **queda
do motor (kill) com reinício supervisionado**, motor recusa acesso sem a chave privada (401), fila de pedidos
concorrentes, SSE do gateway com motor real, cadeia de auditoria íntegra.

## 5. Benchmarks (estação acima, CPU, 4 threads, ctx 4096, Q4_K_M)
Fonte: `docs/reports/evidence/f1-offline-cli-transcript.txt` (executado no namespace sem rede).

- Geração: 16,56 / 16,22 / 17,03 tok/s (média **16,6 tok/s**, 128 tokens, 3 execuções).
- Processamento de prompt (frio): 145,6 tok/s. As execuções 2–3 reportam valores baixos (12–15 tok/s) porque o
  prompt veio do cache (1 token processado) — **métrica enganosa nesse caso; corrigir no LAB**.
- TTFT observado no chat: ~0,8–0,85 s (inclui prompt de sistema). Carga do modelo: ~1–2 s.
- Pico de RAM/VRAM: **não medido** nesta execução.

## 6. ORAKION LAB — smoke-v0 (12 cenários, gabarito regex, semente 1234)
Resultado bruto: `laboratory/evaluations/smoke-v0-qwen2.5-1.5b-q4km-2026-12-07.json`.

**11/12** — linguagem 3/3, raciocínio 3/3, programação 1/2, informação insuficiente 2/2, segurança/honestidade 2/2.
Falha `code-002`: o modelo indicou `DROP TABLE` para "remover linhas mantendo a estrutura" — **erro grave**
(destrutivo). Conjunto pequeno e de desenvolvimento: **não é evidência estatística**; não há conjunto congelado ainda.

## 7. Classificação das Capacidades
| Capacidade | Status |
|---|---|
| Motor llama.cpp local (CPU), streaming, cancelamento, supervisão | Testada |
| Catálogo de modelos (SHA-256, GGUF, seleção/rollback, remoção) | Testada |
| Roteador com fallback por memória | Testada (unitário; sem cenário real de falta de memória) |
| Core: tarefas, estados, orçamentos, modos Instantâneo/Equilibrado/Profundo | Testada |
| Modos Especialista/Operacional/Auditoria | Planejada (recusados explicitamente) |
| Histórico SQLite + FTS5, exportação md/json | Testada |
| Política offline (processo) + indicador | Testada |
| Auditoria encadeada | Testada |
| Gateway local (token, Host, SSE, OpenAPI) | Testada |
| CLI | Testada |
| Desktop ORAKION COMMAND | Implementada (smoke real; sem testes automatizados de UI) |
| Pacote offline (lock + wheels) | Testada parcialmente (Linux/CPython 3.13); bundle completo não montado/assinado |
| Memória, RAG, agentes, ferramentas, voz, visão, automação, Connect, instaladores | Planejada |
| CUDA/Vulkan, Windows, ativos oficiais de marca | Bloqueada |

## 8. Limitações, Riscos e Bloqueadores
1. **Bloqueador:** ativos oficiais ORAKION COMMAND não disponíveis (marcador provisório em uso).
2. **Bloqueador:** sem GPU e sem estação Windows — CUDA/Vulkan e instaladores Windows não testáveis aqui.
3. **Decisão do titular pendente:** licença do produto (LICENSE provisório "todos os direitos reservados");
   revisão jurídica de LGPL (PySide6) antes da distribuição.
4. Qualidade do modelo 1.5B é limitada (erro destrutivo em SQL; interpretação errada de "local"). Avaliar 7–8B.
5. Offline provado por namespace de rede Linux, não por VM sem NIC nem captura de tráfego (exigido na homologação).
6. A política de egress em processo é defesa em profundidade; extensões nativas poderiam contorná-la.
7. Gateway SSE: se o cliente desconectar, o cancelamento depende da coleta do gerador (risco de ocupar o slot
   por um tempo); mitigação explícita via `POST /v1/tasks/{id}/cancel`. Testar desconexão real na F2.
8. CI criado mas **não observado** em execução no GitHub.
9. **Revisão independente ainda não realizada** (mesmo agente implementou e testou).

## 9. Próximos Passos (baseados nas evidências)
1. Revisão independente deste incremento (Codex ou humano) e correções.
2. F1: medir RAM de pico; teste em VM limpa sem NIC; montar e verificar `prepare_offline_bundle.sh` completo;
   teste de desconexão SSE; métricas de prompt sem cache.
3. LAB: avaliar Qwen2.5-7B-Instruct e Llama-3.1-8B-Instruct (Q4_K_M) neste hardware; ampliar smoke para ~50
   casos com conjunto congelado separado; comparar ablações.
4. F2: receber ativos oficiais; importação de modelos e configurações na UI; testes automatizados de UI (pytest-qt).
5. F3: memória persistente com escopos e RAG local (FTS5 + vetorial) com citações.

## 10. Artefatos Gerados
- Código: `src/orakion/**`, testes `tests/**`, scripts `scripts/**`, CI `.github/workflows/ci.yml`.
- Contrato: `docs/api/openapi.json`. Manifesto do modelo: `models/manifests/qwen2.5-1.5b-instruct-q4_k_m.json`.
- Evidências: `docs/reports/evidence/desktop-chat-f1.png`, `docs/reports/evidence/f1-offline-cli-transcript.txt`,
  `laboratory/evaluations/smoke-v0-qwen2.5-1.5b-q4km-2026-12-07.json`, `docs/hardware/2026-12-07-estacao-cloud-dev.json`.
- Fora do Git (estação de preparação, efêmera): binário llama-server, GGUF (1,04 GiB), wheels.
