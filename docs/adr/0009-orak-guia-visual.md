# ADR-0009 — ORAK: guia visual nativo do ORAKION COMMAND

- Status: Aceita. Implementação **Testada** em Linux. Aprovação do proprietário **condicionada** ao logo oficial e
  ao gesto de apontar ("Aprovo após esses detalhes", 2026-12-07): ambos entregues, falta a conferência final
- Data: 2026-12-07
- Fonte: pacote oficial `ORAKION_ORAK_Pacote.zip` (preservado intacto em `docs/design/orak/pacote/`,
  SHA256SUMS conferido) e `COMANDO_CLAUDE.md`.

## Contexto
O proprietário aprovou o personagem ORAK (anel marfim com abertura diagonal, rosto escuro, olhos
vermelho-alaranjados, manto e emblema). Ele deve viver na interface como um guia pequeno, discreto e funcional,
com olhos que acompanham o cursor e expressões ligadas aos estados reais do núcleo. O pacote trouxe um
protótipo PySide6 (`implementacao/orak_widget.py`) explicitamente "não homologado".

## Decisão
1. **Arte original, sem redesenho.** As camadas do pacote são compostas com QPainter. A única alteração de
   pixels é `orak_base_refinada.png`: preenchimento harmônico da elipse facial para remover uma costura que
   aparecia quando os olhos se moviam (`scripts/orak_refine_assets.py`; fora da elipse, nenhum pixel muda). As
   expressões não-neutras são traços luminosos procedurais na mesma cor e brilho dos olhos originais; não há
   boca nem traços infantis.
2. **Separação.** Lógica pura sem Qt (`state.py`, `gaze.py`, `help.py`, `settings.py`) e renderização Qt
   (`widget.py`, `panel.py`). A lógica roda no CI; a renderização é testada em Qt offscreen.
3. **Olhar sem hook global.** Um filtro de eventos na QApplication aceita apenas objetos da própria janela
   (e popups dela). O filtro nunca consome eventos, a posição global do cursor não é lida (não há
   `QCursor.pos`) e nenhuma coordenada é registrada. O olhar tem zona morta de 14 px, limite elíptico
   de 14×8 px de arte (no extremo, o halo ocupa no máximo 0,955 da elipse facial) e amortecimento
   exponencial τ=140 ms por Δt (independente da taxa de quadros). Volta ao centro ao sair da janela ou
   perder o foco.
4. **Estados ligados ao Core.** O `ChatWorker` injeta `task_id` em todos os eventos:
   - task → OBSERVING;
   - reasoning/delta → PROCESSING;
   - done/succeeded → SUCCESS (1,8 s);
   - done/cancelled → IDLE;
   - error, verificação de citações reprovada ou integridade de modelo reprovada → WARNING (8 s ou até o
     clique);
   - ajuda aberta → GUIDING;
   - desativado → DISABLED.

   Eventos de outra tarefa são ignorados (cancelamento e eventos atrasados). Nenhum estado de memória ou de
   agentes é simulado.
5. **Guia contextual honesto.** O catálogo local é verificado por página. Os recursos planejados aparecem
   como "Planejado". O guia não abre balões sozinho: um erro real acende apenas um ponto discreto e a sugestão
   aparece quando o usuário clica. "Mostrar na tela" e "Ir para" só agem com clique explícito. As sugestões
   podem ser silenciadas. Tudo funciona sem modelo carregado.
6. **Layout sem sobreposição.** Cada página tem um `OrakSlot` no canto inferior direito, e o ORAK é
   reposicionado nele ao trocar de página. A altura padrão é 88 px (faixa de 64 a 112). O ORAK pode ser
   recolhido (só a cabeça), ter movimento reduzido ou ser desativado, e as preferências ficam em `ui.json`.
7. **Custo.** O timer é adaptativo dentro da faixa do comando:
   - 60 FPS com o olhar em movimento;
   - 30 FPS em repouso e durante a inferência;
   - parado quando oculto, minimizado, desativado ou em movimento reduzido já acomodado.

8. **Gesto de apontar (GUIDING).** No conceito aprovado, o gesto é a aba lateral do manto erguida como manga.
   - **Camadas:** `scripts/orak_build_pose.py` recorta essa aba da própria arte, pela borda real e pela linha
     laranja interna. O lado do corpo que fica exposto é preenchido por interpolação harmônica com a nova
     silhueta do manto pendente.
   - **Movimento:** em tempo de execução, a aba recebe uma transformação afim de triângulo (`orak/pose.py`).
     O ombro fica fixo sob a gola, a ponta sobe até a direção do alvo e a bainha pende de volta ao corpo, como
     um manto sobre um braço estendido.
   - **Ordem de desenho:** a manga passa sob a gola e o anel.
   - **Direção:** aponta para o painel de ajuda ao abrir e para o controle destacado em "Mostrar na tela". A
     elevação vai de −6° a 24°, limite em que a ponta não cruza o anel. Para alvos à direita, usa a aba do
     outro lado.
   - **Tempo:** ergue em 0,42 s e baixa em 0,34 s. Com movimento reduzido, a pose aparece sem animação; no
     modo recolhido, não há gesto.
   - **Continuidade:** os primeiros 8% do gesto interpolam a arte original e a pose em alfa pré-multiplicado.
     Com progresso 0, o resultado é a arte aprovada pixel a pixel (há teste).
   - **Fidelidade:** não há sprite inventado. Todo pixel da manga vem da aba original.

## Consequências
- Medição real em Xvfb, num núcleo, já com o gesto:
  - ligado em repouso: 6,2% de CPU; desligado: 1,5%;
  - cursor em movimento: 9,7% contra 4,0%;
  - RSS do processo: ~120 MiB (`docs/reports/orak/custo_cpu_ram.json`).
- Os ~4 pontos percentuais em repouso vêm de manter 30 FPS para a flutuação de 1,5 px e a piscada. Baixar o
  repouso para 15 FPS reduziria esse custo, mas sai da faixa de 30–60 FPS do comando. Fica como proposta para
  decisão do proprietário; enquanto isso, "Movimento reduzido" zera o custo em repouso.
- Pendências:
  - validação no Windows (DPI real, Narrador e foco);
  - aprovação visual do proprietário;
  - o logo oficial foi recebido e integrado (ADR-0010).
