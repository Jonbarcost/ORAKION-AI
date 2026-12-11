# ADR-0017 — ORAK vivo e tela limpa (emenda a ADR-0009)

- **Status:** Aceita (2026-12-11), por decisão do proprietário
- **Emenda:** ADR-0009 (ORAK, guia visual) e o guia `docs/design/orak/GUIA-ORAK-PARA-AGENTES.md`

## Decisão do proprietário
1. **Tela limpa:** sem textos no meio da tela inicial; o símbolo oficial fica só como marca d'água centralizada.
   A barra de status mostra só o estado do motor (Pronto, Carregando NN%, Falhou, Sem modelo, Motor ausente) e a
   versão. Nome do modelo, indicador de rede e tok/s saem da barra e ficam nas dicas, na exportação e no
   diagnóstico. O campo de mensagem diz só "Pergunte qualquer coisa…".
2. **ORAK vivo:** em repouso, o ORAK faz cenas automáticas, sem botão de ligar ou desligar: olhar para cima,
   cochilo (olhos fechados e "z"), giro do corpo, giro de 360° da cabeça, brincadeira, subir pela tela e voltar, e
   fisionomias alegre, triste, bravo e surpreso.
3. **Sem desligar:** saem a opção "Exibir o ORAK", o item "Ocultar ORAK" e a opção "Movimento reduzido" do ORAK.

## O que muda em relação à ADR-0009
- A ADR-0009 dizia que as expressões comunicam **só o progresso do sistema**, não emoções. Agora, **em repouso**,
  o ORAK também tem fisionomias e brincadeiras decorativas. Durante uma tarefa real (analisando, gerando, aviso,
  sucesso), a regra original continua: a cena é interrompida na hora e a expressão volta a mostrar o estado real.
- A arte aprovada **não é redesenhada**: as cenas só movem, giram e espelham as camadas existentes; as novas
  fisionomias são variações dos olhos luminosos, sem boca nem traços infantis.
- Continuam proibidos balões ou texto automáticos.

## Consequências
- Custo: as cenas rodam a 60 quadros por segundo enquanto duram (1,4 a 9 s), com 7 a 16 s de calma entre elas, e
  nunca durante uma geração (a CPU fica para o modelo).
- Acessibilidade: a opção de movimento reduzido do ORAK deixa de existir por decisão do proprietário. Se for
  necessária no futuro, volta como opção geral de acessibilidade, não como botão do ORAK.
- Testado: diretor de cenas (só em repouso, variedade, retorno ao repouso), subida pela janela com volta ao canto.
  Falta conferir o efeito visual e o custo de CPU no PC físico.

## Adendo (2026-12-11): tela de preparação
Ao abrir, aparece só o ORAK, grande, fazendo cenas em sequência (sem "subir"), com frases no estilo da preparação
do Windows ("Preparando tudo para você", "Isso pode levar alguns minutos"…), a porcentagem da carga e o indicador
girando. Enquanto isso o modelo de conversa é carregado (`ChatService.warm_up`); a janela principal só abre quando
o ORAKION está pronto. Se a carga falhar, a janela abre e a barra mostra "Falhou" com o motivo.
