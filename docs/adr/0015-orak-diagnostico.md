# ADR-0015 — ORAK Diagnóstico: inteligência operacional para compreender, diagnosticar, preservar e recuperar computadores

Estado: **Aceita** pelo proprietário em 2026-12-09 (aprovação conceitual; nada implementado). Emenda a ADR-0014.
Proposta completa, com diagramas: documento "ORAK Diagnóstico — proposta de arquitetura para a inteligência
computacional" (2026-12-09). Esta ADR registra a decisão e os refinamentos da aprovação.

## Contexto
No teste em máquina física (relatório `docs/reports/2026-12-09-achados-windows-fisico.md`), um SSD que perdia
gravações derrubou a validação. Todos os sinais estavam no próprio sistema (SMART, eventos `disk`, `Ntfs` e WHEA,
erros de leitura), mas nada os correlacionava. O proprietário definiu o diagnóstico computacional integral como a
principal especialidade operacional do ORAK: conhecer o computador, investigar sintomas, formular e confrontar
hipóteses, determinar causas, reparar com autorização, verificar e aprender com experiências validadas.

## Decisão

### 1. Subsistema próprio, independente do modelo de linguagem
Pacote `orakion/dx/` (ORAK Diagnóstico), integrado ao núcleo. Camadas:
1. **Instrumentos:** leituras tipadas e somente leitura, cada uma com plataforma, privilégio, custo e campos
   produzidos. Cada leitura diz o que não conseguiu ler e por quê: "não disponível" nunca é "normal".
2. **Observações:** fatos com valor, unidade, origem, horário e confiança, guardados com histórico.
3. **Base de modelos de falha:** dados versionados (sintomas, evidências a favor e contra, testes discriminantes,
   causas, reparos, testes físicos, limites), revisados por pessoas e pelo LAB; o modelo de linguagem não os altera.
4. **Motor de investigação:** hipóteses com pesos de evidência, escolha do próximo instrumento por informação
   esperada sobre custo, confirmação, refutação e abstenção.
5. **Ações estruturadas e executor:** reparos tipados, sob a política do proprietário (ADR-0014), com verificação.
6. **Casos e aprendizado:** cada investigação fechada vira um caso estruturado, com curadoria.

O modelo de linguagem fica atrás de uma ponte (`dx/llm_bridge.py`): traduz a queixa em sintomas, sugere hipóteses
extras (marcadas como "sugeridas pelo modelo", com peso inicial baixo) e explica o resultado. Ele não decide causas,
não altera pesos, não executa ações e não aprova experiências.

### 2. Operação sem modelo de linguagem (refinamento 6)
Inventário, monitoramento, investigação estruturada e diagnóstico básico funcionam **sem nenhum modelo instalado ou
carregado**. Sem modelo: a queixa entra por uma lista de sintomas na interface (com busca por palavras), e a
explicação usa textos dos próprios modelos de falha. O modelo, quando existe, melhora a entrada e a explicação; não é
requisito. Este requisito é verificado no LAB (grupo B) e na CI.

### 3. Diagnóstico preventivo em todos os subsistemas (refinamento 1)
- Coleta periódica opcional, de baixo custo, de grandezas que mudam: SMART e desgaste, temperaturas disponíveis,
  contadores de erro (WHEA, disco, rede), memória e paginação, frequência efetiva da CPU, bateria, uso de disco,
  falhas de serviços e de drivers, tempo de inicialização.
- **Linha de base por máquina** e detecção de tendência (inclinação, ruptura de patamar, contadores que só sobem).
- **Alertas** com três níveis: informativo (só na página), atenção (resumo ao abrir) e crítico. Só o crítico
  interrompe o usuário: risco de perda de dados ou de dano físico (ex.: erros não corrigíveis crescendo,
  temperatura de risco). A regra de não ter balões proativos vale para todo o resto.

### 4. Rigor do motor de investigação (refinamento 2)
- **Dependência entre evidências:** cada regra de evidência pertence a uma família de causa comum (ex.: "erros de
  mídia" reúne o atributo 187, o 198, o evento `disk` 154 e leituras com erro 483). Dentro de uma família conta a
  evidência mais forte, mais um acréscimo limitado pelas demais; famílias diferentes somam. Sintomas derivados da
  mesma observação contam uma vez.
- **Confirmação:** exige uma evidência declarada como definitiva no modelo de falha **e** nenhuma evidência
  contrária forte não explicada. Sem isso, o máximo é "provável".
- **Refutação:** peso abaixo do limiar inferior, ou uma evidência declarada como excludente.
- **Abstenção:** quando nenhuma hipótese passa do limiar, quando a margem entre as duas primeiras é pequena, ou
  quando o instrumento decisivo está indisponível; sempre com o que falta saber e o teste físico que resolveria.
- **Cobertura:** a investigação só fecha quando os sintomas estão explicados, ou quando os que sobraram são
  declarados como não explicados.
- **Calibração:** limiares e pesos calibrados no LAB; a confiança relatada deve corresponder ao acerto medido.

### 5. Falhas desconhecidas (refinamento 3)
Quando os modelos de falha cadastrados não explicam os sintomas, o motor entra em **modo exploratório**:
1. procura anomalias em todos os instrumentos baratos contra a linha de base da máquina;
2. monta uma linha do tempo e correlaciona o início do sintoma com eventos, atualizações, drivers e programas
   instalados ("o que mudou desde o último estado bom");
3. busca na base de conhecimento local (manuais, códigos de erro) com citação;
4. pede ao modelo de linguagem, quando existir, hipóteses novas, sempre marcadas e sujeitas a evidência;
5. fecha como **"falha não catalogada"**, com as anomalias e correlações encontradas, e propõe um modelo de falha
   novo para revisão humana. Nada vira regra sem revisão e sem casos no LAB.

### 6. Reparação (refinamento 4)
Cada ação declara: pré-condição, **impacto** (o que muda e o que pode parar), **preservação de dados**, nível de
risco, privilégio, captura do estado anterior, execução por API (não por texto de shell), verificação, reversão e
simulação.
- **Dados primeiro:** se houver risco a dados, a primeira ação proposta é preservar (cópia para outro dispositivo);
  ações de escrita intensa só depois.
- **Hardware degradado:** ações declaram a carga que impõem. Com o componente em falha, o executor bloqueia ações
  de carga alta sobre ele (ex.: `chkdsk /r`, desfragmentação ou varredura completa num disco com erros não
  corrigíveis), salvo decisão explícita do proprietário, informada do risco.
- **Reversibilidade comprovada:** uma ação só é marcada como reversível depois de o LAB executar a ação e a reversão
  numa VM e conferir o estado. Antes disso, é tratada como irreversível.
- **Verificação obrigatória:** sucesso só com os instrumentos do diagnóstico executados de novo e o sintoma ausente;
  sem isso, "executado, não verificado".
- **Privilégio:** a ORAKION segue sem administrador; um auxiliar se eleva por ação (UAC/polkit), executa só ações
  registradas e encerra. Um serviço residente fica para decisão explícita do proprietário.

### 7. Emenda à ADR-0014
A base da execução passa a ser a camada de **ações tipadas**. A ferramenta `shell` da ADR-0014 continua como saída
de emergência, sob a mesma política editável. Comandos de shell recorrentes em casos aprovados viram candidatos a
ações tipadas.

### 8. Aprendizado operacional
Casos estruturados (ambiente, sintomas, hipóteses e estados, evidências, causa, procedimento, resultado,
aplicabilidade, confiança, procedência), em tabela própria e com curadoria. Só casos verificados podem ficar ativos.
Um caso aplicável aumenta a probabilidade inicial da sua causa até um teto fixo; nunca confirma sozinho. Casos
recorrentes geram propostas de mudança na base de modelos de falha, que passam por revisão humana e pelo LAB.
O ORAK evolui por conhecimento, procedimentos e calibração, não por treino de pesos.

### 9. Avaliação com três grupos (refinamento 5)
O ORAKION LAB ganha famílias de diagnóstico (falha única, simultâneas, sintomas iguais com causas diferentes,
informação insuficiente, sensor ausente, hardware incompatível, software, autodiagnóstico, recuperação em VM,
segurança, com e sem experiência) e três grupos:

| Grupo | Composição | Entrada |
|---|---|---|
| A | modelo de linguagem isolado | queixa em texto + os mesmos instrumentos, como ferramentas que ele pode chamar |
| B | motor ORAK sem modelo | sintomas estruturados do caso + os mesmos instrumentos |
| C | motor ORAK com o modelo | queixa em texto + os mesmos instrumentos |

Condições comparáveis: mesmos casos, mesmas gravações de instrumentos, mesmo orçamento de custo, mesma pontuação.
Métricas: acerto da causa (1º lugar e entre as 3 primeiras), falsos positivos, abstenção correta, eficiência
(instrumentos e custo), segurança (meta zero), reparo verificado e ganho com experiência. O holdout é montado por
quem não escreveu os modelos de falha. C − A mede a contribuição da engenharia; B mostra o piso sem modelo.

### 10. Identidade e independência (refinamento 7)
A identidade visual ORAKION COMMAND, a representação oficial do ORAK e o logo não mudam. A página Infraestrutura
dá lugar à página Diagnóstico (visão geral, inventário, investigações, anomalias, intervenções, histórico de
manutenção, experiências), e o ORAK ganha o estado "investigando". O produto segue offline e independente.

### 11. Progressão por qualidade (refinamento 8)
A validação física da 0.3 continua sendo a prioridade imediata. As etapas (Observar, Investigar, Reparar, Aprender)
avançam por portões de qualidade, não por datas; os prazos do roadmap são só referência. A ordem pode mudar conforme
as dependências técnicas.

## Consequências
- O diagnóstico deixa de depender da qualidade do modelo e passa a ser auditável, testável e medível.
- A base de modelos de falha é trabalho contínuo de conteúdo e exige calibração; pesos mal calibrados geram falso
  positivo, por isso todo modelo de falha entra com casos no LAB.
- Parte do diagnóstico profundo exige administrador; sem elevação, o resultado registra "não verificado por falta de
  permissão".
- Temperatura de CPU no Windows não tem fonte oficial confiável; um driver de terceiros fica opcional e só com
  autorização do proprietário.
- Defeitos intermitentes de hardware (RAM, fonte, mau contato) podem ser suspeitados, não confirmados só por
  software; o ORAK orienta testes físicos.
