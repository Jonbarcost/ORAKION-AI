# M-0003 — Painel de progresso

Atualizado a cada ~10 minutos durante a missão. Percentuais são estimativas de engenharia, não medições.

| Frente | Escopo | Estado | % |
|---|---|---|---|
| A | Governança: autorização experimental ≠ homologação (ADR-0011) | Implementada e testada | 100 |
| B | Orçamento de raciocínio, resumida, incompleto, cancelamento (ADR-0012) | Implementada e testada (dupla de teste); prova real em andamento | 80 |
| C | Diagnóstico de hardware e seleção adaptativa | Implementada; falta medir gpt-oss sob pressão de memória | 65 |
| D | Memória permanente + aprendizado com curadoria | Planejada | 0 |
| E | Conhecimento documental offline (RAG) | Planejada | 0 |
| F | Caixa de diálogo e comportamentos do ORAK | Planejada | 0 |
| G | Interface e conversa profissional | Planejada | 0 |
| H | Instalador Windows, pacote de modelos, primeira execução | 1º build na CI falhou em 2 testes Windows (corrigidos); pacote local montado | 35 |
| I | Documentação, capturas, vídeo, relatório, roadmap | Planejada | 0 |

**Total estimado: ~25%.**

## Histórico
- 18:57 — total 12% (A 100, C 60, H 15).
- 19:25 — total ~25%. CI Windows: testes de permissão do token (ACL no Windows) e loopback corrigidos.
  Pacote de modelos local montado (gpt-oss-20b, Qwen3.5-9B + mmproj, Qwen2.5-1.5B; 9 min 47 s de hash).
