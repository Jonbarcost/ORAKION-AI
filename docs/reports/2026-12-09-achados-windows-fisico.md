# Achados do teste em Windows físico com SSD degradado (2026-12-08/09)

Máquina de bancada dedicada: Windows 10 recém-formatado, i5-9400, 16 GB, sem Python e sem Visual C++
Redistributable. O SSD (Kingston SUV500 M.2 SATA, 240 GB) perde gravações: 792 erros não corrigíveis,
eventos `disk` 153/154, `Ntfs` 55/98/140, um WHEA fatal, setores ilegíveis (erro 483) e uma tela azul
(`CRITICAL_PROCESS_DIED`). O proprietário autorizou usar o disco até o fim. Evidências detalhadas em
`docs/reports/evidence/m0003/windows-fisico/`.

Classificação: **testado em máquina física, com SSD degradado**. Vale como teste funcional e de robustez,
não como homologação de desempenho.

## 1. Brechas encontradas

| # | Brecha | Impacto para o usuário | Estado |
|---|---|---|---|
| A1 | Motor sem `vcomp140.dll` e dependente do OpenSSL da máquina da CI | Num Windows recém-instalado o motor não abria (0xC0000135) | Corrigido em `f6e2224`; a CI confere todas as DLLs importadas |
| A2 | `installer.nsi` lido como ANSI | Acentos errados no instalador e nos atalhos | Corrigido em `f6e2224` (UTF-8 com BOM) |
| A3 | Diagnóstico dizia "[OK] engine" com o motor sem executar | Falha escondida | Corrigido em `f6e2224` (código de saída conferido) |
| A4 | Atalho "Diagnóstico ORAKION" só conferia o tamanho dos modelos | Modelo corrompido no disco aparecia como OK | Corrigido em `b61d195` (`--deep`) |
| A5 | A conferência de SHA-256 logo após gravar lê pelo cache do Windows | Uma gravação perdida passa como íntegra até o cache ser descartado | **Aberto** (ver 2.2) |
| A7 | Instalação silenciosa (`/S`) abria uma janela de aviso que esperava clique | Automação travada até alguém clicar OK | Corrigido (todas as mensagens com `/SD`; código de saída 3 para pacote divergente) |
| A6 | Barra de status mostra "● Pronto" com "Modelo: nenhum" | Mensagem contraditória | **Aberto** (cosmético) |

## 2. O que funcionou

- `pack verify` recusou todos os downloads corrompidos antes de instalar.
- A primeira execução tratou a falta de modelos sem travar, com a explicação do ORAK e as opções
  "Tentar novamente" e "Continuar mesmo assim".
- O hardware foi reconhecido corretamente e o ajuste escolheu 6 threads e um modelo por vez.
- O repositório git na máquina continuou íntegro depois da tela azul (`git fsck`).

## 3. Decisões de arquitetura propostas

### 3.1 Integridade por blocos no manifesto (prioridade alta)
Hoje o manifesto tem um SHA-256 por arquivo. Proposta: acrescentar a lista de SHA-256 por bloco
(por exemplo, 64 MiB), gerada a partir do arquivo de referência.

O que isso habilita:
- **Localizar o dano:** dizer qual trecho do modelo está corrompido, e não só "arquivo corrompido".
- **Reparo automático:** com rede liberada pelo usuário, baixar só os blocos ruins da revisão fixada
  (HTTP Range), como foi feito à mão neste teste com 146 blocos de 1 MiB em vez de 12 GB.
- **Montagem a partir de várias cópias:** juntar blocos bons de downloads diferentes.
- **Conferência por amostragem ao carregar:** checar alguns blocos aleatórios a cada carga, a custo baixo.

O SHA-256 do arquivo inteiro continua sendo a prova final.

### 3.2 Leitura de verificação sem cache (prioridade alta)
No Windows, abrir o arquivo com `FILE_FLAG_NO_BUFFERING` para conferir o que está no disco, e não o que
ficou em cache. No Linux, `posix_fadvise(DONTNEED)` antes de ler, ou `O_DIRECT`. Aplicar em `pack verify`,
na importação para o catálogo e no diagnóstico `--deep`.

### 3.3 Gravação durável (prioridade média)
Gravar modelos com write-through ou `fsync` antes de declarar a cópia concluída, e conferir depois sem
cache. Gravar o progresso de operações longas (cópia, reparo) de forma durável, para retomar após queda.

### 3.4 Retomada após queda (prioridade média)
Instalação, cópia e reparo de modelos devem ser retomáveis: estado persistido por bloco, sem recomeçar
arquivos de 12 GB do zero depois de uma tela azul ou de uma queda de energia.

### 3.5 Diagnóstico de saúde do disco (prioridade média)
O diagnóstico deve ler os sinais que o próprio sistema já tem: eventos `disk` 153/154 e `Ntfs` 55/98 no
Windows, SMART quando disponível, e o estado do volume. Com eles, avisar "o disco deste computador
apresenta falhas de hardware" antes de o usuário culpar o aplicativo.

### 3.6 Download resiliente (prioridade média)
Se o produto passar a baixar modelos, usar retomada por tamanho real do arquivo, sem repetição automática
que reescreva trechos, e conferir por blocos. A combinação `-C -` com `--retry-all-errors` do curl foi
descartada neste teste.

## 4. Registro do sistema corrompido (2026-12-09, ~00:34)
Durante o reparo dos modelos instalados, o Windows não iniciou: "o arquivo de Registro do sistema
está ausente ou contém erros", arquivo `\Windows\system32\config\system`, código `0xc0000017`. É o
desfecho esperado de um SSD que perde gravações e cujo reparo automático na inicialização foi desligado
a pedido do proprietário. Nenhum dado do projeto se perdeu: código e evidências estavam no repositório
remoto. Os modelos baixados e a conversa da sessão local ficaram no disco.

Atualização: numa nova tentativa (Enter na tela de recuperação), o Windows voltou a iniciar. A máquina
segue em uso, sabendo que a próxima falha pode ser definitiva.

## 5. Encerramento da rodada (2026-12-09, ~00:45)
Depois de mais uma tela azul, o programa instalado perdeu arquivos (`python313.dll` e o índice NTFS da pasta
`_internal`), e os modelos copiados para a instalação também se corromperam; as cópias de origem em
`C:\ORAKION-Teste\modelos` ainda conferiam. A sessão estava reimportando os modelos por link, sem gravar,
quando a máquina caiu de novo. A rodada terminou **sem a primeira resposta do modelo em máquina física**.

Alcançado nesta máquina: instalação, verificação de integridade, motor iniciando sem o Visual C++
Redistributable, primeira execução guiada pelo ORAK e a interface completa. A conversa com modelo fica
para a próxima rodada, com disco saudável, refazendo o roteiro §6 do início.

## 6. Pendências do proprietário
- Teste de memória (`mdsched.exe`), adiado.
- Troca do SSD por um NVMe M.2 2280 (a placa B360M AORUS GAMING 3 tem um segundo slot M.2) para a
  validação de desempenho que vale para homologação.
