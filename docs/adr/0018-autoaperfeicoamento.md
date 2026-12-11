# ADR-0018 — Autoaperfeiçoamento com portão de qualidade

- **Status:** Aceita (2026-12-11); primeira parte implementada (bateria e portão)
- **Contexto:** o proprietário quer que o ORAKION se aperfeiçoe sozinho. Um sistema que muda a si mesmo sem medir
  pode piorar sem ninguém perceber, ou ser "ensinado" errado. A bateria da validação física mostrou como o modelo
  erra com confiança.

## Decisão
1. **O que pode melhorar sozinho, sem aprovação:** memória e casos (com a curadoria que já existe), base de
   conhecimento, estatísticas de velocidade e de roteamento por máquina.
2. **O que melhora por proposta, com portão:** prompt de sistema, regras do roteador, limiares, novas ferramentas,
   modelos novos e ajuste fino. Cada proposta roda a **bateria pelo caminho real do produto**
   (`orakion battery`) e só é promovida se **nenhum cenário piorar** e o total não cair (`battery.compare`).
3. **O que nunca muda sozinho:** o código em produção, a política de comandos e as permissões. Mudança de código
   segue o ciclo: proposta → testes → bateria → assinatura do proprietário → instalação com volta automática.
4. **Conjunto reservado:** a bateria `lab-v3-raciocinio` (12 cenários, embutida no produto) nunca entra na base
   de conhecimento do ORAKION. Cenários novos vêm de casos reais do proprietário, e o gabarito é conferido por
   programa antes de entrar.

## Consequências
- `orakion battery` grava o relatório em `logs/lab/` (JSON e Markdown) com nota, ferramentas usadas, tok/s e tempo.
- O gabarito aprova todos os cenários e as respostas erradas reais da 1ª rodada reprovam (teste automático).
- Próximo passo: rodar a bateria no PC físico com a versão nova (o "depois" da 1ª rodada manual: P1 2/2, P3 0/2,
  P4 0/2) e registrar a comparação.
