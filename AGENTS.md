# Organização dos Agentes de Engenharia

| Papel | Agente | Responsabilidade |
|---|---|---|
| Implementador principal | Codex (quando disponível) | Implementação de módulos por fase |
| Auditor independente | Claude | Revisão, testes adversariais, evidências; também implementou F0/F1 nesta sessão por indisponibilidade de outros agentes |
| Ambiente de implementação/manutenção | Cursor | Manutenção e refatorações |
| Design / pesquisa / otimização / testes | outros, se disponíveis | sob demanda |

## Regras
- Branch isolada por agente/tarefa (`claude/...`, `codex/...`); integração somente após testes e revisão.
- Um responsável por módulo por vez (sem edição simultânea conflitante). Declarar posse no PR.
- Decisões em ADR (`docs/adr/NNNN-*.md`). Cada etapa gera commit, evidência e relatório (`docs/reports/`).
- Não presumir ferramentas/agentes indisponíveis. Solicitar intervenção humana só para dependência externa
  real, credenciais, decisão irreversível ou conflito de requisitos.
- Classificar capacidades: Planejada, Em Desenvolvimento, Implementada, Testada, Homologada, Bloqueada.
- Diferenciar teste unitário, integração simulada (dupla de teste) e prova operacional real.

## Pendente de Revisão Independente
Os incrementos 0.1.0.dev0 e 0.2.0.dev0 foram implementados e autotestados pelo mesmo agente. **Revisão
independente (Codex/humano) ainda não realizada** — requisito antes de promover a versão. Pontos que pedem
olhar independente em 0.2.0.dev0: (1) as 3 correções de avaliadores do LAB v1 (rev 1.1) feitas após observar
respostas do gpt-oss-20b; (2) limiares do classificador e da recuperação; (3) estimativas de memória do
planejador frente a medições reais em GPU.
(4) ORAK (ADR-0009): avaliar a fidelidade à arte aprovada (inclusive o preenchimento da elipse facial e as
expressões procedurais), a amplitude do olhar (14×8 px de arte) e o custo de 30 FPS em repouso.
(5) Gesto de apontar (`orak/pose.py`, `scripts/orak_build_pose.py`) e vetorização do logo (ADR-0010):
conferir a fidelidade visual com o proprietário; substituir pela versão vetorial original do logo, se existir.
(6) Elevação Professional (`docs/reports/2026-12-07-elevacao-professional.md`): conferir a classificação
"real" ou "avaliador" de cada falha e os candidatos à revisão 1.2 dos avaliadores; conferir a regra de que
execuções parciais não contam para a qualidade nem para a aprovação.
(7) M-0003 (0.3.0.dev0), também implementado e autotestado pelo mesmo agente. Pontos que pedem olhar independente:
   - orçamento de raciocínio (ADR-0012): tetos de tempo por modo e a passada de síntese;
   - limiares da avaliação de memória: Jaccard 0,8 / 0,45 / 0,15 e detecção de contradição por números e negação;
   - limiar semântico 0,45 e RRF k=60 do conhecimento: a validação com 13/14 usou um corpus montado pelo próprio
     agente;
   - instalador NSIS e build PyInstaller: só testados na CI, sem execução em Windows físico;
   - fidelidade da nova caixa de diálogo do ORAK à identidade aprovada.
(8) ORAK Diagnóstico (ADR-0015, aceita em 2026-12-09; ainda sem código). Quando implementado, pedem olhar independente:
   - pesos, famílias de evidência e limiares de confirmação, refutação e abstenção da base de modelos de falha;
   - o holdout do LAB de diagnóstico deve ser montado por quem não escreveu os modelos de falha;
   - a comparação entre os grupos A, B e C precisa de condições iguais de acesso às evidências;
   - ações marcadas como reversíveis precisam de prova da reversão em VM.
