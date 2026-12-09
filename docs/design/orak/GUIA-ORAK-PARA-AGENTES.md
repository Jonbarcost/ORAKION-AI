# ORAK — guia completo para agentes

Este é o guia de referência sobre o ORAK, para qualquer agente que vá desenhar, programar, documentar ou falar sobre
ele. A fonte da verdade é o repositório `jonbarcost/orakion-ai`, branch `claude/new-session-lw4ev9`. Este guia
resume as decisões (ADR-0009, ADR-0010, ADR-0015) e o código que existe hoje (v0.3.0.dev0).

## 1. Quem é o ORAK

O ORAK é o **guia visual e, a partir da ADR-0015, o agente operacional** da ORAKION AI. Ele vive no canto inferior
direito do ORAKION COMMAND, a interface desktop.

- **Hoje (implementado):** guia da interface. Os olhos seguem o cursor dentro da janela, as expressões mostram o
  estado real do sistema e ele abre a ajuda contextual quando o usuário clica nele. Ele aponta com a manga do manto
  para o que está explicando.
- **Futuro (ADR-0015, aceita, sem código):** inteligência operacional especializada em compreender, diagnosticar,
  preservar e recuperar computadores. Ganha o estado visual "investigando".

**Personalidade:** misteriosa, calma, inteligente, observadora e prestativa.

**Regra central:** as expressões comunicam o **progresso do sistema**, não emoções nem consciência. O ORAK nunca
finge pensar, sentir ou fazer algo que o núcleo não está fazendo.

## 2. Identidade visual (não redesenhar)

A arte aprovada pelo proprietário é `pacote/referencias/ORAK_conceito_aprovado.png`. Ela é a referência
prioritária e deve ficar intacta.

**Elementos obrigatórios:**

| Elemento | Descrição |
|---|---|
| Anel | branco-marfim, com abertura diagonal |
| Rosto | elipse escura dentro do anel |
| Olhos | dois, luminosos, vermelho-alaranjados; sem pupila, sem boca |
| Manto | escuro, com abas laterais; a aba erguida faz o papel de manga ao apontar |
| Emblema | no peito |
| Corpo | flutuante, sem pernas |

**Proibido:**

- redesenhar o personagem ou "melhorar" a arte;
- transformá-lo em robô genérico, mascote infantil ou personagem de jogo;
- adicionar boca, sobrancelhas caricatas ou traços infantis;
- usar a cabeça do ORAK como logo, ou derivar o logo do ORAK (são coisas separadas, ver seção 3);
- usar o vídeo de identidade como fundo permanente;
- aplicar o vermelho-alaranjado em bordas e áreas grandes (ele é pontual).

**Paleta do personagem** (pacote aprovado):

| Token | Cor | Uso |
|---|---|---|
| Marfim (anel, luz) | `#F5EDE4` | anel e brilhos |
| Acento (núcleo) | `#FF4E37` | olhos e halo; pontual |
| Fundo | `#0B1221` | azul-marinho profundo |
| Núcleo do brilho dos olhos | `#FFB08A` | camada interna dos traços luminosos |
| Centro quente | `#FFE6D2` | linha mais clara do traço |

## 3. Marca ORAKION (separada do ORAK)

O logo oficial é a marca institucional. Ele não é o ORAK, e o ORAK não é o logo.

- **Original:** `marca/orakion_logo_oficial.png` (PNG 1536×2730, SHA-256
  `dd270c73326b76c38b97e4e8485413fcf56c21a53567ea0f4995c822405e0dbf`), sem alteração.
- **Vetores medidos (ADR-0010):** `orakion_logo.svg` (completo, vertical), `orakion_simbolo.svg` (anel aberto com
  ponto vermelho) e `orakion_wordmark.svg` ("ORAKION"). A fidelidade foi verificada por IoU contra o original:
  anel 0,989, ponto 0,990, wordmark 0,996 (`extracao.json`).
- **Cores medidas no logo:** marfim `#F4F1EA`, vermelho `#FE4625`. No logo valem essas; no ORAK, as da paleta do
  personagem.
- **Uso:**
  - barra lateral: logo completo;
  - tela inicial: o símbolo como marca d'água a 9% de opacidade;
  - ícone do aplicativo: o símbolo sobre uma placa azul-marinho arredondada.
- Se aparecer um original vetorial (SVG, AI, PDF), ele substitui a vetorização.

## 4. Tema da interface ORAKION COMMAND

Fonte única: `src/orakion/command/theme.py`.

| Token | Cor | Uso |
|---|---|---|
| `NAVY` | `#0B1221` | fundo |
| `PANEL` | `#0F1A2E` | painéis |
| `PANEL_2` | `#132238` | painéis internos |
| `BORDER` | `#1E2B45` | bordas |
| `TEXT` | `#E8EDF5` | texto |
| `MUTED` | `#8C9BB5` | texto secundário |
| `IVORY` | `#F5EDE4` | destaques claros |
| `ACCENT` | `#FF4E37` | ação primária, seleção, estado |
| `ACCENT_HOVER` | `#FF6A55` | hover do acento |
| `SELECT` | `#1A2C4E` | item selecionado |

Estilo: azul-marinho profundo, branco, acento vermelho-alaranjado pontual, tipografia moderna, topologia de rede
discreta ao fundo, layout limpo.

## 5. Arte e camadas usadas em tempo de execução

Todas as camadas estão num canvas de **279×409 px**, alinhadas pixel a pixel (`assets/orak/`).

| Arquivo | O que é |
|---|---|
| `orak_base_refinada.png` | corpo aprovado; a única alteração é o preenchimento harmônico da elipse facial, para remover a costura que aparecia com os olhos em movimento (`scripts/orak_refine_assets.py`) |
| `orak_base_animavel.png` | base do pacote com a região dos olhos reconstruída (referência) |
| `orak_olhos.png` | olhos originais, expressão calma |
| `orak_pose_*.png` + `orak_pose.json` | camadas do gesto de apontar: aba esquerda e direita, corpo exposto de cada lado, cabeça e gola, recortadas da própria arte (`scripts/orak_build_pose.py`) |

**Coordenadas na arte:**

- olho esquerdo (107, 148), olho direito (182, 148);
- emblema (143, 289);
- cabeça (modo recolhido): retângulo de 0,0 a 279×252;
- eixo de simetria x = 138,25;
- pivôs da manga: esquerdo (100, 271), direito (176,5, 271).

A proporção nunca é esticada. A altura na tela vai de 64 a 112 px; o padrão é 88 px.

## 6. Estados e expressões

Máquina de estados: `src/orakion/command/orak/state.py`. Prioridade quando há conflito:
**DISABLED > WARNING > PROCESSING > OBSERVING > GUIDING > SUCCESS > IDLE**.

| Estado | Quando (evento real) | Expressão dos olhos | Efeito | Texto acessível |
|---|---|---|---|---|
| IDLE | sem tarefa | calma: olhos originais, com piscada a cada 4–9 s | flutuação de 1,5 px | "Em repouso" |
| GUIDING | ajuda aberta pelo usuário | prestativa: arco ∩ | gesto de apontar com a manga | "Orientando" |
| OBSERVING | evento `task` / `status` / `route` / `context` | observadora: pálpebra superior reta, inclinada para o centro | arcos de varredura discretos no anel | "Analisando o pedido" |
| PROCESSING | evento `reasoning` / `delta` | concentrada: arco ∪ fino, olhos semicerrados | pulso suave do halo | "Gerando resposta" |
| SUCCESS | `done` com `succeeded`, por 1,8 s | prestativa: arco ∩ | um único anel suave na base | "Resposta concluída" |
| WARNING | erro, citação inválida, integridade reprovada ou resposta incompleta; por 8 s ou até o clique | preocupação discreta: cantos internos elevados, olho menor | ponto discreto; nunca balão automático | o texto do erro |
| DISABLED | desativado pelo usuário | calma, sem animação | nenhum; não captura eventos | "ORAK desativado" |

**Regras:**

- eventos de outra tarefa (atrasados ou cancelados) são ignorados;
- cancelamento volta direto ao repouso;
- nenhum estado de memória, agentes ou ferramentas é simulado;
- as expressões não-neutras são traços luminosos desenhados nas mesmas coordenadas e na mesma cor dos olhos
  originais (`widget.py`, `_eye_path`). Não existem sprites inventados.

## 7. Olhar

Código: `src/orakion/command/orak/gaze.py`.

- **Fonte:** só eventos Qt da própria janela e das janelas filhas, como menus. Não existe hook global, não há leitura
  de `QCursor.pos` e nenhuma coordenada é guardada ou transmitida.
- **Movimento:**
  - zona morta de 14 px de tela;
  - deslocamento máximo de 14×8 px de arte, num limite elíptico (no extremo, o halo ocupa no máximo 0,955 da elipse
    facial: os olhos nunca saem do rosto);
  - deslocamento máximo a partir de 220 px de distância, com saída suave (ease-out).
- **Suavização:** amortecimento exponencial com τ = 140 ms por Δt, independente da taxa de quadros; o Δt é limitado
  a 0,25 s, para não haver salto depois de uma pausa.
- **Volta ao centro** ao sair da janela ou perder o foco.

## 8. Gesto de apontar (GUIDING)

Código: `src/orakion/command/orak/pose.py`.

- A aba lateral do manto vira manga por uma transformação afim de triângulo: o ombro fica fixo sob a gola, e a ponta
  sobe na direção do alvo.
- Elevação de −6° a 24°: nesse limite, a ponta não cruza o anel. Para alvos à direita, usa a aba do outro lado.
- Ergue em 0,42 s e baixa em 0,34 s.
- Os primeiros 8% do gesto interpolam a arte original e a pose. Com progresso 0, o resultado é a arte aprovada pixel
  a pixel (há teste).
- Não há gesto no modo recolhido; com movimento reduzido, a pose aparece sem animação.

## 9. Comportamento e ajuda contextual

- **Posição:** canto inferior direito de cada página, num `OrakSlot`; nunca sobre mensagens, campo de digitação ou
  controles.
- **Clique ou Enter no ORAK:** abre a caixa de diálogo (`panel.py`) com o tópico da tela atual e "Outros tópicos".
  - Visual: cartão escuro translúcido, cantos de 14 px, sombra pintada e uma ponta apontando para o ORAK.
  - Posição: acima do ORAK quando há espaço; senão, abaixo; sempre dentro da janela.
  - Entrada em 160 ms e saída em 120 ms, desligadas com movimento reduzido.
- **"Mostrar"** destaca o controle e **"Ir para"** navega; os dois só acontecem por clique explícito. O ORAK
  **nunca executa ações** operacionais.
- **Catálogo local verificado** (`help.py`): funciona sem modelo e sem rede. Só descreve o que existe; o que não
  existe aparece como "Planejado".
- **Sem balões proativos.** Um erro real acende só um ponto discreto. Exceção prevista na ADR-0015: alerta crítico de
  risco de perda de dados ou de dano físico.
- **Preferências** (`ui.json`):
  - `orak_enabled` (padrão: ligado);
  - `orak_height` (64–112, padrão 88);
  - `orak_collapsed`, só a cabeça (padrão: não);
  - `orak_reduced_motion` (padrão: não);
  - `orak_suggestions_muted` (padrão: não).
- **Acessibilidade:** foco por teclado, dica (tooltip), nome e descrição acessíveis com o estado atual.

## 10. Desempenho

- Timer adaptativo: 60 FPS com o olhar em movimento; 30 FPS em repouso e durante a inferência; parado quando oculto,
  minimizado, desativado ou em movimento reduzido já acomodado.
- Em tarefas com mais de 20 s, a animação para, e o brilho fica estático e discreto, para a CPU ficar com o modelo.
- Medido em Xvfb, num núcleo:
  - repouso: 6,2% de CPU ligado e 1,5% desligado;
  - cursor em movimento: 9,7% contra 4,0%;
  - memória do processo: ~120 MiB (`custo_cpu_ram.json`).

## 11. Voz e texto do ORAK

- Primeira pessoa, calmo, curto, preciso e prestativo. Exemplo do catálogo: "Sou o guia visual do ORAKION. Minhas
  expressões mostram o estado real do sistema."
- Sem exclamações, sem emojis, sem infantilizar, sem prometer o que não existe.
- Explica o que um recurso faz e como usar; quando algo falhou, diz o que aconteceu e o que fazer.
- Linguagem adaptável (ADR-0015): "Simples" para o usuário comum, "Técnico" com os números e as evidências.

## 12. Estado e pendências

| Item | Estado |
|---|---|
| ORAK no ORAKION COMMAND, estados, olhar, ajuda, gesto | Testado (Linux, Qt offscreen e Xvfb) |
| Primeira execução conduzida pelo ORAK | Testada na CI Windows; vista em PC físico em 2026-12-09 |
| Logo oficial vetorizado | Testado (IoU ≥ 0,989) |
| Windows: DPI real, Narrador e foco | Pendente |
| Aprovação visual final do proprietário | Pendente |
| Estado "investigando" e narração do ORAK Diagnóstico | Planejado (ADR-0015) |
| Revisão independente (fidelidade da arte, preenchimento facial, amplitude do olhar, custo em repouso) | Pendente (`AGENTS.md`, pontos 4 e 5) |

## 13. Mapa de arquivos

| Caminho no repositório | Conteúdo |
|---|---|
| `docs/design/orak/pacote/` | pacote original aprovado, intacto, com `SHA256SUMS.txt` |
| `docs/design/brand/original/` | logo oficial original |
| `src/orakion/command/assets/orak/` | camadas usadas em tempo de execução |
| `src/orakion/command/assets/brand/` | SVGs do logo e `extracao.json` |
| `src/orakion/command/orak/` | `state.py`, `gaze.py`, `help.py`, `pose.py`, `widget.py`, `panel.py` |
| `src/orakion/command/theme.py`, `brand.py` | tokens de cor e renderização do logo |
| `docs/adr/0009-orak-guia-visual.md`, `0010-logo-oficial.md`, `0015-orak-diagnostico.md` | decisões |
| `docs/reports/2026-12-07-orak.md`, `docs/reports/orak/` | relatório, capturas de todos os estados, vídeo e medições |
| `scripts/orak_refine_assets.py`, `orak_build_pose.py`, `brand_extract_logo.py`, `orak_capture.py` | scripts reproduzíveis |
