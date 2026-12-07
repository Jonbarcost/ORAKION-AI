# ADR-0012 — Orçamento de raciocínio, resposta resumida e resultado incompleto

- Status: Aceita (M-0003, v0.3.0.dev0)
- Contexto: na elevação Professional, o Qwen3.5-9B com raciocínio gastou os 2 048 tokens do limite pensando
  (rec-003: 8 305 caracteres de raciocínio, `finish_reason=length`, 550 s) e não entregou resposta. O gpt-oss-20b
  raciocina mesmo no esforço baixo e, com o limite de resposta do modo (768), corria o mesmo risco.

## Decisão
1. O limite total de tokens é dividido em **orçamento de raciocínio** e **reserva para a resposta**
   (reserva = max(512, limite de resposta do modo), nunca acima de metade do total).
2. O raciocínio tem **tempo máximo** por modo (Instantâneo 30 s, Equilibrado 240 s, Profundo 600 s, nunca acima de
   60% do tempo total) e esse tempo **se adapta** à velocidade medida do modelo neste computador
   (1,5 × orçamento ÷ tokens/s). Máquina rápida não espera à toa; máquina lenta não pensa indefinidamente.
3. Famílias que sempre raciocinam (gpt-oss) recebem margem própria de 1 024 tokens além do limite de resposta.
4. **Fallback**: se o raciocínio estoura (tokens ou tempo) antes de qualquer resposta — ou termina por limite/tempo
   sem resposta — o fluxo é interrompido e uma **segunda passada sem raciocínio** (Qwen: `enable_thinking=false`;
   gpt-oss: esforço baixo) gera uma **resposta resumida**, com o início e o fim do raciocínio parcial como notas
   internas. Evento `notice` (`kind=summarized`) e métricas `answer_mode=resumida`, `passes=2`.
5. **Incompleto**: resposta cortada por limite de tokens (`finish_reason=length`) ou pelo tempo do modo é
   preservada e marcada (`incomplete=true`, `incomplete_reason`, `notice kind=incomplete`). Só falha
   (`ORK_BUDGET_EXCEEDED`) quando não há nenhuma resposta.
6. **Cancelamento** do usuário continua imediato nas duas passadas e não dispara fallback; o motor continua
   utilizável na pergunta seguinte (recuperação). Tarefas interrompidas por reinício já viram `interrupted`.
7. O texto do raciocínio nunca é exibido nem persistido (só contagem, orçamento e estado).

## Consequências
- Respostas resumidas são sinalizadas: o usuário sabe que a análise não foi completa.
- O LAB continua medindo o modelo sem este mecanismo (execuções de avaliação não passam pelo orquestrador), para
  não mascarar a qualidade intrínseca.
- Parâmetros (frações, tetos) são configuração revisável; a revisão independente deve conferi-los.
