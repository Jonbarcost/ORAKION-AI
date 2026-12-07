# Roadmap

Classificação: **Planejada · Em Desenvolvimento · Implementada · Testada · Homologada · Bloqueada**.
"Testada" = testes automatizados passando (unit e/ou motor real); "Homologada" exige os portões da seção 24.

## F0 Fundação
| Item | Status |
|---|---|
| Inventário de ambiente/hardware | Testada |
| Repositório, layout, `.gitignore` | Implementada |
| ADRs iniciais (0001–0005) | Implementada |
| Contratos (Engine, Manifest, OpenAPI, eventos de tarefa) | Testada |
| CI (lint + testes sem pesos) | Implementada (workflow ainda não observado em execução no GitHub) |
| Modelo de ameaças e licenças | Implementada (revisão jurídica pendente) |
| Smoke tests / LAB smoke-v0 | Testada (11/12 no modelo F1) |

## F1 MVP Offline
| Item | Status |
|---|---|
| Motor real local (llama.cpp CPU) | Testada (offline, namespace sem rede) |
| Importação de modelo validado | Testada |
| CLI com chat streaming e cancelamento | Testada |
| Desktop mínimo com streaming e cancelamento | Implementada (smoke real offscreen; sem teste automatizado de UI no CI) |
| Histórico SQLite pesquisável | Testada |
| Detecção de hardware | Testada (Linux); Windows não testado |
| Indicador offline real | Implementada (política + interfaces; captura de tráfego pendente) |
| Gateway local | Testada |
| Teste sem NIC em VM limpa | Planejada (namespace de rede usado como aproximação) |
| Pacote experimental | Em Desenvolvimento (lock offline testado; bundle não assinado) |
| Backends CUDA/Vulkan | Bloqueada (sem GPU na estação) |
| Windows | Bloqueada (sem estação Windows) |
| Modelo 7–8B avaliado | Substituída pela elevação Professional (abaixo) |

## Elevação Professional (determinação de 2026-12-07)
| Item | Status |
|---|---|
| Manifesto v2 (família, nível, papéis, metadados de arquitetura, avaliação) | Testada |
| Planejador de recursos CPU/GPU/híbrido (KV, contexto, MoE `--n-cpu-moe`) | Testada (unidade); GPU/híbrido **Bloqueada** para prova real (sem GPU) |
| Pool de modelos com LRU e orçamento RAM/VRAM | Testada (unidade); 2 residentes reais não medidos |
| Classificador de tarefas e roteamento por qualidade LAB | Testada (unidade) |
| Raciocínio (Qwen3/3.5 `enable_thinking`, gpt-oss `reasoning_effort`) | Testada (motor real, LAB) |
| Chamada de ferramentas no motor (somente avaliação; execução = F4) | Testada (LAB, motor real) |
| Visão (Qwen3.5-9B + mmproj) | Em Desenvolvimento: sonda real 3/3 (texto, contagem, gráfico); benchmark de visão Planejado |
| gpt-oss-20b MXFP4 | Testada no LAB: dev 68/71 (esforço baixo), holdout 14/14; **não aprovado** (aguarda decisão humana) |
| Qwen3-14B Q4_K_M | Testada no LAB: dev 65/71, holdout 13/14; **não aprovado**; Q8_0 **Bloqueada** (RAM) |
| Qwen3-14B Q5_K_M / Q6_K | **Planejada (avaliação futura)**: retirada da missão de elevação por decisão do proprietário (2026-12-07); arquivos baixados, roteiro declarado (5 categorias) |
| Qwen3.5-9B Q4_K_M | Testada no LAB: dev 68/71, holdout 14/14; **não aprovado** |
| Qwen3.5-27B, Qwen3-32B, Qwen3-30B-A3B | **Bloqueada (hardware)** — manifestos e procedimento prontos |
| Qwen4-35B-A3B, Qwen3.8-27B, Gemma 4 26B-A4B/31B, gpt-oss-120b | **Bloqueada (hardware)** — investigação registrada |
| Aprovação de qualquer modelo | Pendente de decisão humana — gpt-oss-20b, Qwen3.5-9B e Qwen3-14B têm dev+holdout completos; execuções parciais não contam (imposto no código) |
| ORAK — guia visual (olhar, estados do Core, ajuda contextual, gesto de apontar) | Testada (Linux); aprovação do proprietário condicionada a logo e gesto, ambos entregues; Windows pendente (ADR-0009) |
| Logo oficial na interface | Testada (ADR-0010) |
| ORAKION LAB rumo a 2.000 cenários | Em Desenvolvimento: 445 (v1 85 autorais congelados + v2 360 paramétricos) |

## F2–F9
| Fase | Escopo | Status |
|---|---|---|
| F2 Interface ORAKION COMMAND | ativos oficiais, sessões, anexos, configurações, modelos, métricas, acessibilidade | Em Desenvolvimento: ORAK, Memória, Conhecimento e Configurações Testados; logo oficial integrado (ADR-0010); anexos e métricas Planejados |
| F3 Memória e RAG | memória com escopos/versões/esquecimento real, ingestão texto/Markdown, FTS5 BM25, citações verificadas | **Em Desenvolvimento** — 1º incremento Testado (unidade/contrato); vetorial, PDF/DOCX e extração automática de memórias Planejadas |
| F4 Ferramentas e agentes | Guardian de execução, sandbox, aprovações, Coordinator/Engineer/Analyst/Auditor | Planejada |
| F5 Multimodalidade | OCR, visão, whisper.cpp, TTS, documentos | Planejada |
| F6 Workspace e automação | scheduler persistente, checkpoints, curadoria | Planejada |
| F7 Central e Client | LAN autenticada, RBAC, TLS, multiusuário | Planejada |
| F8 Connect | SDK, conector VISION opcional (desabilitado por padrão) | Planejada |
| F9 Distribuição | DEB/EXE/MSI, pacotes offline assinados, atualização/rollback, SBOM, 120 h | Planejada |
