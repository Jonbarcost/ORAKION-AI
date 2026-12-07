# M-0003 — Painel de progresso

Atualizado a cada ~10 minutos durante a missão. Percentuais são estimativas de engenharia, não medições.

| Frente | Escopo | Estado | % |
|---|---|---|---|
| A | Governança: autorização experimental ≠ homologação (ADR-0011) | Implementada e testada | 100 |
| B | Orçamento de raciocínio, resumida, incompleto, cancelamento (ADR-0012) | Implementada, testada e com prova real (Qwen3.5-9B) | 100 |
| C | Diagnóstico de hardware e seleção adaptativa | Implementada; falta medir gpt-oss sob pressão de memória | 65 |
| D | Memória permanente + aprendizado com curadoria | Implementada e testada (CLI, API, interface) | 100 |
| E | Conhecimento documental offline (RAG híbrido) | Implementada; validada com 15 documentos reais (13/14) | 100 |
| F | Caixa de diálogo e comportamentos do ORAK | Implementada e testada (Qt offscreen) | 100 |
| G | Interface e conversa profissional | Implementada e testada; capturas reais em andamento | 90 |
| H | Instalador Windows, pacote de modelos, primeira execução | Primeira execução gráfica pronta; CI Windows voltou a rodar | 50 |
| I | Documentação, capturas, vídeo, relatório, roadmap | Iniciando | 5 |

**Total estimado: ~78%. Restante estimado: 3–4 h.**

## Histórico
- 18:57 — total 12% (A 100, C 60, H 15).
- 19:25 — total ~25%. CI Windows: testes de permissão do token (ACL no Windows) e loopback corrigidos.
  Pacote de modelos local montado (gpt-oss-20b, Qwen3.5-9B + mmproj, Qwen2.5-1.5B; 9 min 47 s de hash).
- (atualização anterior) — total ~42% (B 95, D 70, E 85, H 40).
- 19:48 — total ~78%. D, E e F concluídas; G implementada (commit 4734a99). CI voltou a executar: a falha do
  CI Linux foi a dependência pypdf não declarada (corrigida no mesmo commit).
