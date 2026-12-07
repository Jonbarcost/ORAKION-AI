# ORAKION AI PROFESSIONAL — MISSÃO ORAK
## Direção Visual ORAKION COMMAND e Implementação do Assistente Animado

Claude, você permanece responsável por todo o desenvolvimento e implementação do ORAKION AI. Integre esta missão ao trabalho em andamento sem interromper a evolução cognitiva e os benchmarks. Preserve a independência do ORAKION VISION, funcionamento offline e integração externa opcional. Trabalhe incrementalmente sobre o repositório ORAKION-AI e não altere o outro produto.

### 1. Referência visual aprovada

A imagem `referencias/ORAK_conceito_aprovado.png` foi aprovada pelo proprietário como referência oficial do personagem. Preserve a silhueta, proporções, anel branco-marfin com abertura diagonal, rosto escuro, olhos luminosos vermelho-alaranjados, manto escuro, emblema no peito e corpo flutuante. Personalidade misteriosa, calma, inteligente, observadora e prestativa. Não infantilizar, não redesenhar como robô genérico, não adicionar boca caricatural, não transformar a interface em um jogo. Use os recortes e o vídeo como suporte à identidade. Paleta de referência do personagem: #F5EDE4, #FF4E37, #0B1221. Cor de marca pontual; nada de bordas laranja generalizadas.

### 2. Identidade da aplicação

Preservar ORAKION COMMAND: azul-marinho profundo, branco, acentos vermelho-alaranjados da marca, tipografia moderna, topologia de rede discreta, layout limpo. Logo oficial quando disponível; não recriar a marca institucional a partir da arte do mascote. Tela inicial com marca d'água e campo de instruções destacado; menu retrátil, conversa central, controles técnicos em painéis dedicados. Animações procedurais leves, opcionais, associadas a eventos reais. Sem navegador obrigatório. Não usar o vídeo como fundo permanente.

### 3. Assets e implementação

Inspecionar o pacote. O corpo e olhos estão em PNGs transparentes separados de 279 × 409 pixels. Centros oculares aproximados no canvas: esquerdo (107,148), direito (182,148). Compor as camadas na mesma escala e coordenadas. O recorte neutro com olhos originais serve para comparação. Não esticar a arte; manter proporção. O script de referência PySide6 ilustra a composição e o rastreamento local, mas exige teste e adaptação ao projeto. Refinar máscaras, região facial e detalhes do manto mantendo fidelidade à prancha. Caso seja criado um rig profissional, separar anel, rosto, olhos, manto, braços e emblema; criar estados adicionais conforme as poses aprovadas. Não alegar que o pacote contém malha 3D ou sprites finais de todas as poses.

### 4. Rastreamento ocular obrigatório

Os olhos deverão seguir o cursor dentro de toda a janela do ORAKION AI, inclusive quando o cursor estiver sobre a conversa e os menus. Usar eventos Qt da própria janela, nunca hooks globais de mouse. Converter coordenadas para o espaço local do personagem. Calcular vetor normalizado entre rosto e cursor, aplicar zona morta e limitar deslocamento para impedir que olhos saiam da face. Interpolar suavemente usando delta de tempo (e.g. amortecimento exponencial de 100–180 ms), sem saltos. Acompanhar olhos de forma coerente; opcional inclinação mínima da cabeça, sem alterar o desenho. Quando sair da janela ou perder foco, retornar suavemente ao centro. Sem registro persistente, transmissão ou armazenamento de coordenadas. Respeitar movimento reduzido e desligar o timer quando oculto. Não afetar seleção de texto, cliques ou rolagem da aplicação. Testar janelas múltiplas, DPI e resize.

### 5. Tamanho e comportamento

Preferir altura de 64–96 px no modo compacto, até 112 px se necessário à legibilidade, com escala configurável e teste de DPI. Canto inferior direito da área de conteúdo, sem sobrepor mensagens, campo de digitação ou controles. Pode ser recolhido a ícone pequeno, ocultado ou desativado completamente. Flutuação leve (1–2 px no tamanho de tela), piscadas ocasionais, brilho moderado, sem flashes, sem sons por padrão. Cliques abrem ajuda contextual. Suportar teclado, foco, tooltip, leitor de tela e opção de movimento reduzido. Não seguir o mouse fora da aplicação.

### 6. Estados funcionais

- IDLE: repouso, flutuação discreta e olhar interativo.
- GUIDING: gesto apontando ou destaque discreto de um controle autorizado; explicar como utilizar o recurso.
- OBSERVING: expressão observadora durante análise real.
- PROCESSING: expressão concentrada durante geração ou execução real, sem simular pensamento interno.
- SUCCESS: reação breve quando o resultado tiver confirmação.
- WARNING: expressão de preocupação discreta quando houver falha real, com texto acessível.
- DISABLED/HIDDEN: sem captura de eventos desnecessária e sem animação.

Conectar a máquina de estados a eventos reais do Core. O estado visual deve informar progresso, não representar emoções reais nem consciência. Não inventar eventos de memória ou agentes ainda indisponíveis. Priorizar interrupção, erros e retorno ao repouso. Prever cancelamento e eventos atrasados de tarefas concorrentes.

### 7. Assistente contextual

Criar um guia de ajuda vinculado à tela ativa, com catálogo local de instruções verificadas. Explicar modelos, sessões, memória, projetos, anexos e recursos realmente implementados. Quando necessário, destacar o alvo acessível e permitir navegação mediante clique explícito. Não abrir balões repetitivos nem mensagens proativas invasivas. Permitir silenciar sugestões. Não criar permissões próprias: qualquer ação operacional passa pelo Guardian. Ajuda básica deve funcionar mesmo sem modelo carregado. Não prometer funcionalidades planejadas.

### 8. Engenharia

Preservar o stack nativo Qt/PySide6 existente. Usar QWidget/QPainter ou Qt Quick/QML conforme arquitetura já implantada. Centralizar tokens visuais, assets e estados, separar presenter/controller de renderização. Processar inferência fora da thread gráfica. Sem dependências de rede, fontes ou animações via CDN. Empacotar assets no instalador e testar resolução de caminhos após instalação. Usar temporizador adaptativo de 30–60 FPS, pausar quando oculto/minimizado e reduzir atividade durante inferência ou pressão de recursos. Evitar carregar o vídeo ou imagens grandes a cada frame. Medir impacto real em CPU/RAM e latência do modelo no hardware disponível.

### 9. Testes e critérios

Validar rastreamento em todas as regiões da janela, retorno ao centro, limitação de deslocamento, clique, ocultação, movimento reduzido, DPI de 100/150/200%, resize, janelas múltiplas, ausência de hook global e de tráfego externo, estado real do Core, ausência de bloqueio de controles, desempenho com geração simultânea, empacotamento offline e recuperação após reinício. Medir consumo com ORAK ativo e desativado. Testar continuidade dos testes existentes. Registrar Windows como pendente se o ambiente não permitir validação real. Submeter capturas de todas as poses/estados implementados e vídeo curto demonstrando o olhar seguindo o mouse. Exigir aprovação visual do proprietário antes de declarar o personagem finalizado.

### 10. Entregáveis

Componente ORAK nativo integrado; assets organizados e rastreáveis; máquina de estados; guia contextual; configurações de tamanho, ocultação e movimento reduzido; testes; documentação; capturas reais e vídeo de demonstração; relatório com commit, branch, testes, métricas, limitações e pendências. Preservar a prancha aprovada intacta. Não alegar homologação sem evidência. Prosseguir com o desenvolvimento geral da ORAKION AI Professional.

**ORAK — Presença discreta. Inteligência operacional. Identidade ORAKION COMMAND.**
