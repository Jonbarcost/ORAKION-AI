# Roadmap ORAKION AI (após M-0003)

Estados: Planejada · Em Desenvolvimento · Implementada · Testada · Homologada · Bloqueada.

## Próxima etapa — homologar a 0.3.0 (pré-requisito para promover a versão)
| Item | Estado | Depende de |
|---|---|---|
| Validação física em Windows 11 x64, 16 GB, sem GPU (roteiro em `docs/instalacao/windows.md` §6) | Em Desenvolvimento: teste funcional em curso numa máquina com SSD degradado; a validação de desempenho exige disco saudável | SSD novo |
| Revisão independente dos incrementos 0.2 e 0.3 (lista em `AGENTS.md`) | Planejada | Codex ou revisor humano |
| Pacote real de modelos (~20 GB) montado e conferido pelo proprietário | Planejada | proprietário |
| Assinatura de código do instalador (evitar alerta SmartScreen) | Planejada | certificado do proprietário |

## 0.4 — Execução de comandos no computador (ADR-0014, prioridade do proprietário)
| Item | Estado | Prioridade |
|---|---|---|
| Ferramenta `shell` proposta pelo modelo e executada pelo núcleo, com confirmação | Planejada | alta |
| Classificador determinístico de risco (leitura, alteração, profunda, destrutiva) | Planejada | alta |
| Política editável pelo proprietário (perfis Padrão e Técnico, listas de permissão e bloqueio), versionada e auditada | Planejada | alta |
| Elevação pontual via UAC; tarefas longas com progresso e cancelamento; desfazer quando possível | Planejada | alta |
| Cenários adversariais no LAB (encadeamento, injeção por documento, tentativa de alterar a política) | Planejada | alta |

## 0.4 — Robustez de integridade e hardware (achados do Windows físico)
Detalhes em `docs/reports/2026-12-09-achados-windows-fisico.md`.

| Item | Estado | Prioridade |
|---|---|---|
| SHA-256 por bloco no manifesto: localizar dano, reparo automático por HTTP Range, conferência por amostragem | Planejada | alta |
| Verificação sem cache do sistema (`FILE_FLAG_NO_BUFFERING` / `O_DIRECT`) em `pack verify`, importação e `--deep` | Planejada | alta |
| Gravação durável de modelos (write-through/`fsync`) e conferência posterior sem cache | Planejada | média |
| Instalação, cópia e reparo retomáveis após queda (estado por bloco) | Planejada | média |
| Diagnóstico de saúde do disco (eventos `disk`/`Ntfs`/WHEA, SMART, contadores do Windows, estado do volume): `orakion disk` e seção no diagnóstico | Implementada (testada com os dados reais do SSD que falhou; falta prova em disco físico) | — |
| Barra de status coerente sem modelo ("Sem modelo" em vez de "Pronto") | Planejada | baixa |

## 0.4 — Modo portátil (SSD externo ou pendrive, totalmente offline)
| Item | Estado | Prioridade |
|---|---|---|
| Dados ao lado do executável quando houver o marcador `portable` (hoje: `%LOCALAPPDATA%\OrakionAI`, ou `ORAKION_HOME`) | Planejada | alta |
| Catálogo com caminhos relativos ao dispositivo, para funcionar com outra letra de unidade em outro PC | Planejada | alta |
| Ajuste de hardware refeito a cada computador hospedeiro, sem perder o catálogo | Planejada | alta |
| Preferir carregar o modelo inteiro na RAM quando a mídia for USB (mmap a partir do pendrive é lento) | Planejada | média |
| Segredos em exFAT (sem ACL): aviso e alternativa | Planejada | média |
| Preparar dispositivo portátil a partir do instalador (`/D=` + pacote de modelos), com verificação de integridade | Planejada | média |

## 0.4 — Qualidade e alcance
- Revisão 1.2 dos avaliadores do LAB e nova rodada completa dev + holdout (execuções parciais não contam).
- Imagens na base de conhecimento via modelo de visão (hoje: Planejada; anexos de imagem só na conversa).
- OCR de PDFs digitalizados (hoje informado como não suportado).
- Aceleração por GPU (Vulkan/CUDA) com validação real; o planejador híbrido já existe.
- Aprendizado operacional: sugerir experiências verificadas a partir de tarefas concluídas, sempre com curadoria.
- Vídeo de demonstração com inferência real no Windows.

## 0.5 — Produto
- Páginas hoje "Planejadas": Inteligência, Projetos, Agentes, Automações, Criação, Laboratório na interface.
- Voz local (entrada e saída), com o mesmo princípio offline.
- Atualizador offline (pacote de atualização assinado).
