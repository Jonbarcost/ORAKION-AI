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
| Modelo 7–8B avaliado | Planejada |

## F2–F9
| Fase | Escopo | Status |
|---|---|---|
| F2 Interface ORAKION COMMAND | ativos oficiais, sessões, anexos, configurações, modelos, métricas, acessibilidade | Bloqueada parcialmente (ativos oficiais não recebidos); demais Planejada |
| F3 Memória e RAG | ingestão, FTS5+vetorial, citações, memória com escopos, exclusão, backup | Planejada |
| F4 Ferramentas e agentes | Guardian de execução, sandbox, aprovações, Coordinator/Engineer/Analyst/Auditor | Planejada |
| F5 Multimodalidade | OCR, visão, whisper.cpp, TTS, documentos | Planejada |
| F6 Workspace e automação | scheduler persistente, checkpoints, curadoria | Planejada |
| F7 Central e Client | LAN autenticada, RBAC, TLS, multiusuário | Planejada |
| F8 Connect | SDK, conector VISION opcional (desabilitado por padrão) | Planejada |
| F9 Distribuição | DEB/EXE/MSI, pacotes offline assinados, atualização/rollback, SBOM, 120 h | Planejada |
