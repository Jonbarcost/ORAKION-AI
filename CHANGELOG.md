# Changelog

## [Não lançado]
### Decidido
- ADR-0015 (aceita): ORAK Diagnóstico — subsistema próprio, independente do modelo de linguagem, para
  compreender, diagnosticar, preservar e recuperar computadores; funciona sem modelo instalado; avaliação no LAB
  com três grupos (modelo isolado, motor sem modelo, motor com modelo). Emenda a ADR-0014: ações tipadas são a
  base da execução. Roadmap reorganizado em portões de qualidade; a validação física da 0.3 segue primeiro.

### Corrigido (estabilidade em PC modesto — validação física, ciclo 1)
- Carga do modelo sem tempo fixo (ORA-2): o motor espera enquanto houver progresso real (memória, leitura de
  disco, CPU, log) e só falha se ficar parado por `load_stall_s` (120 s) ou passar de `load_max_s` (1 h). A carga
  acontece ANTES do relógio da resposta, que não é mais consumido por um HD lento. Cancelar interrompe a carga.
- Estado real na barra (ORA-5): Motor ausente, Carregando NN%, Falhou (com o motivo), Sem modelo ou Pronto. Um
  modelo cuja carga falhou deixa de aparecer como "em memória".
- "Carregando o modelo… NN% · 1 min 20 s" na conversa durante a carga (ORA-6).
- Anexos (ORA-3): o modelo de busca só sobe se houver RAM livre (tamanho + 768 MiB); sem folga, o documento é
  lido com busca por palavras e o ORAK avisa. Qualquer erro de um anexo vira mensagem, sem fechar o programa.
- Registro de falhas (ORA-4): exceções em `logs/crash-*.log`, falhas nativas em `logs/faults.log`; se a sessão
  anterior terminou de forma abrupta, a abertura seguinte avisa e aponta o registro.
- Exportação da conversa com modelo, modo, tok/s, tokens, tempo total e tempo até a primeira palavra (ORA-9).
- O motor não abre janela de console no Windows.

### Adicionado (ferramentas de verificação — ADR-0016, ORA-8)
- Ciclo agente no orquestrador: o modelo chama ferramentas, o ORAKION executa fora do modelo e devolve o resultado
  (até 4 rodadas). Métricas registram as chamadas.
- `calcular`: contas exatas com semântica de C e de registradores, sem `eval`.
- `simular_x86`: simulador de x86-64 (sintaxe Intel) para conferir assembly com valores concretos.
- Prompt de sistema com identidade do ORAK, método de simular antes de concluir e regras de honestidade (ORA-7).
- Enter envia a mensagem; Shift+Enter quebra a linha.

### Corrigido (limite de ferramentas — bancada Kaggle de 2026-12-12)
- Ao esgotar as 4 rodadas de ferramenta com o modelo ainda pedindo outra, a resposta saía **vazia** (nota 0 no
  rac-007, que fez 4 chamadas). Agora há uma última passada sem ferramentas, com a instrução de responder com o que
  já voltou; a métrica `tool_limit` registra quando isso acontece. Correção geral, não ajustada a cenário do holdout.

### Corrigido (classificador de risco — teste físico de 2026-12-11)
- `| Format-Table` e `| Format-List` eram classificados como destrutivos (a regra de `format` pegava o cmdlet de
  saída); agora só `Format-Volume` e `format X:` são destrutivos.
- `(Get-Volume C).SizeRemaining/1GB` (propriedade de objeto) era "alteração que exige administrador"; agora é
  leitura. Chamada de método (`(Get-Item x).Delete()`) continua sem ser leitura.

### Adicionado (comandos como administrador — ADR-0014)
- Comando que exige administrador abre o UAC do Windows só para ele (PowerShell elevado e oculto, saída lida de
  arquivo temporário apagado em seguida); UAC negado vira "recusado"; no Linux, `sudo -n`.
- Política: `elevar_administrador` (padrão: sim). O aviso de confirmação diz que o Windows vai pedir a permissão.
- Sem validação em Windows físico ainda.

### Adicionado (comandos no computador — ADR-0014, primeira parte)
- O ORAKION pode propor comandos (PowerShell/bash) e receber a saída real. Risco medido por regras fixas, política
  do proprietário (perfis Padrão, Técnico e Laboratório, listas de bloqueio), confirmação na tela e auditoria.

### Adicionado (autoaperfeiçoamento com portão — ADR-0018)
- `orakion battery`: bateria de raciocínio e honestidade (12 cenários reservados) pelo caminho real do produto,
  com relatório e portão de promoção (nenhum cenário pode piorar).

### Mudado (ADR-0017, pedido do proprietário)
- Tela inicial limpa: só a marca d'água do símbolo, centralizada. Barra de status só com o estado do motor e
  "ORAK" no canto (a versão fica na dica).
- ORAK vivo em repouso: olhar para cima, cochilo, giro, giro de 360° da cabeça, brincadeira, subir pela tela,
  fisionomias alegre, triste, bravo e surpreso. Sem botão de ligar ou desligar.
- Preparação ao abrir: só o ORAK pequeno, em movimento, sobre a área de trabalho (sem fundo e sem texto); a janela
  principal abre sozinha com o modelo já carregado, e a primeira resposta não espera a carga.

## [0.3.0.dev0] — 2026-12-07 (experimental, não homologado) — Missão M-0003
### Adicionado
- Governança (ADR-0011): autorização experimental do proprietário, um estado distinto de homologação.
  - gpt-oss-20b MXFP4: principal experimental (esforço baixo).
  - Qwen3.5-9B Q4_K_M: complementar experimental (visão/contingência).
  - Qwen3-14B: somente laboratório.
  - Qwen2.5-1.5B: Lite/contingência, sem ferramentas.
- Diagnóstico de hardware (Windows/Linux) e ajuste adaptativo:
  - threads, contexto e quantos modelos ficam residentes;
  - um modelo profissional por vez abaixo de 24 GiB;
  - plano "memória ajustada" (mmap) para MoE em RAM limitada;
  - `orakion diagnose`.
- Orçamento de raciocínio (ADR-0012):
  - reserva para a resposta e tempo máximo adaptado à velocidade medida;
  - síntese resumida quando o raciocínio estoura;
  - marcação de resposta incompleta;
  - cancelamento imediato.
  - Prova real: Qwen3.5-9B passou de 550 s sem resposta para uma resposta resumida em 337 s.
- Memória permanente v2:
  - tipos contextual, episódica, semântica, procedimental, pessoal e projeto;
  - avaliação nova / conhecida / contradição / correção;
  - versões, validade, confiança e procedência;
  - curadoria: propostas da IA e experiências ficam pendentes;
  - exportação e importação;
  - "lembre que…" na conversa.
- Conhecimento offline (ADR-0013):
  - formatos PDF, Word, Excel, CSV, JSON, código, logs, texto e pastas;
  - embeddings locais (Qwen3-Embedding-0.6B) e busca híbrida (RRF);
  - citações com página, planilha ou seção.
  - Validação com 15 documentos reais: 13/14 na busca híbrida contra 10/14 só por palavras.
- ORAK:
  - nova caixa de diálogo translúcida, com entrada/saída animadas, posicionamento adaptativo e movimento reduzido;
  - modo discreto em tarefas longas (animação parada);
  - reações a memória, resposta resumida e resposta incompleta.
- Interface:
  - campo de conversa integrado, com anexos, modo, seletor de modelo e indicadores reais;
  - Markdown seguro com destaque de código;
  - copiar, editar, regenerar, buscar e exportar;
  - fundo discreto de topologia;
  - páginas Memória e Conhecimento renovadas;
  - assistente gráfico de primeira execução conduzido pelo ORAK.
- Instalador Windows 11 x64 (PyInstaller + NSIS, 7 etapas, por usuário):
  - gerado na CI Windows;
  - pacote offline de modelos com manifesto SHA-256 (`orakion pack build/verify`);
  - guia `docs/instalacao/windows.md`.
- Evidências:
  - capturas reais com inferência local (`scripts/m0003_capture.py`);
  - medição sob pressão de memória (`scripts/measure_memory_pressure.py`).
### Mudado
- Dependências declaradas: pypdf, python-docx, openpyxl (núcleo) e pygments (desktop), com hashes no lock.
- Barra de status e menu lateral sem textos técnicos (detalhes em dicas e texto acessível).
- A conversa só mostra como fonte o documento que a resposta cita.
- Saúde do disco (`orakion disk` e seção no diagnóstico): junta SMART, contadores de confiabilidade do
  Windows, eventos `disk`, `Ntfs` e WHEA dos últimos 30 dias e o estado dos volumes, e dá um veredito em
  português (trocar o disco, verificar o cabo, acompanhar o desgaste). Erros não corrigíveis reprovam o
  diagnóstico mesmo quando o Windows diz "Healthy". Testado com os valores reais do SSD que falhou.
  Só contam eventos de nível erro ou alerta: a CI mostrou que o Windows grava o evento Ntfs 98 também como
  informação ("volume saudável").

### Corrigido
- Permissão do token no Windows (ACL via icacls).
- Caminhos POSIX na indexação de pastas no Windows.
- Redação de "senha é X".
- Motor llama.cpp no Windows: as DLLs do runtime do Visual C++ agora vão na pasta do motor. Num Windows
  recém-instalado, sem o Visual C++ Redistributable, o motor não iniciaria. O runtime estático foi tentado e
  descartado: com os módulos de CPU carregados dinamicamente, o motor falhava ao gerar texto.
- Achados do teste em Windows 10 físico recém-formatado (o motor encerrava com 0xC0000135, DLL não encontrada):
  - faltava `vcomp140.dll` (OpenMP do Visual C++), agora distribuída junto do motor;
  - o motor dependia do OpenSSL achado na máquina da CI; agora é compilado sem OpenSSL (`LLAMA_OPENSSL=OFF`),
    que o uso offline não precisa;
  - a CI passou a conferir todas as DLLs importadas pelo motor contra uma lista fechada de DLLs do Windows;
  - o diagnóstico mostrava o motor como OK sem ele executar; agora o código de saída é conferido e traduzido;
  - os acentos do instalador saíam errados ("DiagnÃ³stico"): o script NSIS agora é UTF-8 com BOM e o
    `makensis` recebe `/INPUTCHARSET UTF8`.
- O atalho "Diagnóstico ORAKION" agora recalcula o SHA-256 de todos os modelos (`--deep`). No teste em
  máquina física, um modelo corrompido no disco depois da instalação aparecia como OK no diagnóstico rápido,
  que só confere o tamanho.
- Instalação silenciosa (`/S`) não abre mais janelas que esperam clique: todas as mensagens têm resposta
  padrão (`/SD`), e um pacote de modelos com arquivo divergente termina com código de saída 3.

## [0.2.0.dev0] — 2026-12-07 (experimental, não homologado)
### Mudado
- Roteador: a qualidade vem só de execuções dev completas; um subconjunto (por exemplo, só as falhas) não conta.
- Aprovação de modelo: exige dev e holdout **completos**.
- Atalhos Ctrl+Enter/Esc da conversa só valem com o foco nela (evita ambiguidade com o Esc do painel do ORAK).
- Direcionamento Professional (ADR-0006): Qwen2.5-1.5B passa a referência de engenharia, Lite e contingência.
- Roteador reescrito: qualidade medida no LAB × viabilidade de memória, decisão explicada (evento `route`).
- Modos com orçamentos separados para respostas com raciocínio.
### Corrigido
- Empacotamento: `orak_pose.json` e `extracao.json` incluídos no package-data.
### Adicionado
- Elevação Professional: avaliações reais no LAB (dev e holdout) de gpt-oss-20b, Qwen3.5-9B e Qwen3-14B,
  anexadas aos manifestos (`scripts/lab_attach_manifests.py`), sem nenhuma aprovação.
  - Inclui a reprodução das falhas do 1.5B, o raciocínio nas falhas do modo direto e a sonda de visão.
  - Relatório: `docs/reports/2026-12-07-elevacao-professional.md`.
- ORAK (ADR-0009): guia visual nativo do ORAKION COMMAND com a arte aprovada.
  - Olhos acompanham o cursor só por eventos Qt da própria janela.
  - Estados ligados aos eventos reais do Core.
  - Ajuda contextual verificada por página.
  - Recolher, movimento reduzido e ocultar.
  - Capturas, vídeo com cursor real em Xvfb e medição de CPU em `docs/reports/2026-12-07-orak.md`.
  - Aprovação visual do proprietário e validação no Windows pendentes.
- Logo oficial ORAKION (ADR-0010): vetorizado por medição a partir do PNG do proprietário (IoU ≥ 0,989), na
  barra lateral, como marca d'água da tela inicial e como ícone da janela; o marcador provisório foi removido.
- ORAK: gesto de apontar em GUIDING. A aba do manto da arte aprovada vira uma manga erguida (afim de
  triângulo) e aponta para o painel ou para o controle destacado.
- Interface: páginas Memória, Conhecimento e Configurações; tokens de tema ORAKION COMMAND (`command/theme.py`).
- Manifesto v2, planejador CPU/GPU/híbrido, pool de modelos (LRU, RAM/VRAM), classificador de tarefas
  (ADR-0007); `orakion models plan|profile|attach-eval|decide`, `orakion route`.
- Motor: raciocínio (`reasoning_content`), `chat_template_kwargs`, `reasoning_effort`, chamadas de ferramenta,
  argumentos extras por plano (`-ngl`, `--n-cpu-moe`, KV quantizado, `--mmproj`).
- Aprovação de modelo bloqueada sem relatórios LAB dev+holdout do mesmo SHA-256.
- F3 (ADR-0008): memória persistente auditada, base documental local com FTS5, citações verificadas;
  API `/v1/memory` e `/v1/knowledge` (antes 501), CLI `memory`/`docs`, fontes no ORAKION COMMAND.
- ORAKION LAB v1 (85 cenários autorais, dev/holdout, segurança de ferramentas, Wilson IC95, p50/p95, pico de
  RSS), v2 paramétrico (360, gabarito calculado), reavaliação de respostas armazenadas (avaliadores 1.1).
- Manifestos de 11 modelos e procedimento de instalação/avaliação (`docs/procedures/`).
### Removido
- `scripts/lab_run.py` (substituído por `scripts/lab_eval.py`).

## [0.1.0.dev0] — 2026-12-07 (experimental, não homologado)
### Adicionado
- F0: estrutura do repositório, ADRs 0001–0005, CI (lint + testes), `requirements.lock` com hashes,
  inventário de hardware da estação de desenvolvimento, modelo de ameaças, inventário de licenças.
- F1 (primeira fatia vertical): Core com tarefas/estados/orçamentos/cancelamento; adaptador llama.cpp em
  processo isolado com supervisão; catálogo de modelos com SHA-256 e metadados GGUF; roteador com fallback
  por memória; SQLite com migrações, backup e FTS5; política offline e auditoria encadeada; CLI;
  desktop ORAKION COMMAND (PySide6); gateway FastAPI local com OpenAPI versionado.
- LAB: cenários `smoke-v0` (12) e executor com registro de parâmetros e resultados brutos.
