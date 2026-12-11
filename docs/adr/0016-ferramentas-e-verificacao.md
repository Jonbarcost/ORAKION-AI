# ADR-0016 — Ferramentas de verificação e ciclo agente

- **Status:** Aceita (2026-12-11), implementada na 0.3.x (ORA-8)
- **Contexto:** a bateria de raciocínio mostrou que a base de conhecimento resolve consultas (P1: 2/2), mas não o
  raciocínio (P3 e P4: 0/2). O modelo encontrou a informação certa e concluiu errado, com confiança, sem conferir.
  O orquestrador não usava ferramentas (`tool_calls` sempre 0).

## Decisão
1. **Ciclo agente** no orquestrador: o modelo pode pedir ferramentas; o ORAKION as executa fora do modelo e devolve
   o resultado; até `MAX_TOOL_ROUNDS = 4` rodadas por resposta. O resultado vira mensagem `tool` e a resposta final
   deve se basear nele.
2. **Ferramentas de nível 0** (leitura e cálculo, não alteram o computador):
   - `calcular`: inteiros exatos e frações, sem `eval` (só nós permitidos da árvore sintática), com funções de
     semântica de C e de registradores (`cdiv`, `cmod`, `s32`, `u32`, `hi32`, `sar`…), limites de tamanho;
   - `simular_x86`: subconjunto de x86-64 em sintaxe Intel, com flags, registradores parciais, memória e pilha,
     limite de passos e erros de divisão (#DE) reportados.
3. **Custo em PC só com CPU:** os esquemas das ferramentas só vão no prompt quando a tarefa pede (classificador
   `code`/`reasoning` ou sinais de conta/assembly) e só para famílias com template de ferramentas.
4. **Ações no computador** (níveis 1 a 3) seguem a ADR-0014 emendada pela ADR-0015, em etapa própria.

## Consequências
- Medida de aceite: P3, P4 e P7 da bateria passam de 0 para 2 pontos no PC físico, sem piorar as demais.
- O simulador é conferido contra Python em milhares de casos (comparações com e sem sinal, aritmética, deslocamentos,
  registradores parciais) e contra as rotinas da bateria.
- Ainda **não homologado**: falta a rodada no PC físico com o modelo real chamando as ferramentas.
