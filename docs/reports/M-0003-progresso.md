# M-0003 — Painel de progresso

Atualizado a cada ~10 minutos durante a missão. Percentuais são estimativas de engenharia, não medições.

| Frente | Escopo | Estado | % |
|---|---|---|---|
| A | Governança: autorização experimental ≠ homologação (ADR-0011) | Implementada e testada | 100 |
| B | Orçamento de raciocínio (ADR-0012) | Implementada, testada, prova real | 100 |
| C | Diagnóstico de hardware e seleção adaptativa | Implementada; medição real sob pressão de memória corrigiu o repack | 100 |
| D | Memória permanente + aprendizado com curadoria | Implementada e testada | 100 |
| E | Conhecimento documental offline (RAG híbrido) | Implementada; validada (13/14) | 100 |
| F | Caixa de diálogo e comportamentos do ORAK | Implementada e testada | 100 |
| G | Interface e conversa profissional | Implementada, testada, capturas e vídeo reais | 100 |
| H | Instalador Windows, pacote de modelos, primeira execução | Build completo na CI (VM 16 GB sem GPU), interface instalada abre | 100 |
| I | Documentação, capturas, vídeo, relatório, roadmap | Concluída | 100 |

**Implementação da missão: concluída (100%).**
**Homologação: não declarada** — depende de validação em Windows físico e revisão independente.

## Histórico
- 18:57 — total 12% (A 100, C 60, H 15).
- 19:25 — total ~25%. CI Windows: testes de permissão do token (ACL no Windows) e loopback corrigidos.
  Pacote de modelos local montado (gpt-oss-20b, Qwen3.5-9B + mmproj, Qwen2.5-1.5B; 9 min 47 s de hash).
- (atualização anterior) — total ~42% (B 95, D 70, E 85, H 40).
- 19:48 — total ~78%. D, E e F concluídas; G implementada (commit 4734a99). CI voltou a executar: a falha do
  CI Linux foi a dependência pypdf não declarada (corrigida no mesmo commit).
- 21:05 — total ~95%. Primeiro build Windows completo na CI (VM 16 GB, sem GPU). Medição real mostrou que o
  repack do llama.cpp deixava o gpt-oss sem proteção de memória: corrigido no planejador. Vídeo real gravado.
- 21:25 — implementação concluída. Build Windows final verde (run 47920641954), com a interface instalada abrindo
  depois da correção dos executáveis de mesmo nome. Homologação pendente: Windows físico + revisão independente.
