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
O incremento 0.1.0.dev0 foi implementado e autotestado pelo mesmo agente. **Revisão independente
(Codex/humano) ainda não realizada** — requisito antes de promover a versão.
