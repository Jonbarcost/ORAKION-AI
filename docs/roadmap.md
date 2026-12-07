# Roadmap ORAKION AI (após M-0003)

Estados: Planejada · Em Desenvolvimento · Implementada · Testada · Homologada · Bloqueada.

## Próxima etapa — homologar a 0.3.0 (pré-requisito para promover a versão)
| Item | Estado | Depende de |
|---|---|---|
| Validação física em Windows 11 x64, 16 GB, sem GPU (roteiro em `docs/instalacao/windows.md` §6) | Bloqueada | máquina física do proprietário |
| Revisão independente dos incrementos 0.2 e 0.3 (lista em `AGENTS.md`) | Planejada | Codex ou revisor humano |
| Pacote real de modelos (~20 GB) montado e conferido pelo proprietário | Planejada | proprietário |
| Assinatura de código do instalador (evitar alerta SmartScreen) | Planejada | certificado do proprietário |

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
