# Validação em máquina física — v0.3.0.dev0 (roteiro `docs/instalacao/windows.md` §6)

**Data:** 2026-12-08. **Executor:** Claude (auditor), acompanhado pelo proprietário.
**Estado:** **Em andamento.**
- **Build `6ddd7fe`:** ficou bloqueado porque o motor não iniciava (A1).
- **Build `f6e2224`:** o motor inicia e os acentos estão corretos (§6).
- **Falta:** o pacote de modelos e os itens 3 a 8 do roteiro.
- **Bloqueio atual (A4, §7):** o SSD desta máquina registra erros de hardware de E/S e perde gravações.

Nada desta rodada é homologação.

Legenda:
- **Testado em máquina física:** executado neste computador, com o resultado observado aqui.
- **Homologado:** roteiro §6 completo e aprovado. **Nenhum item chegou a esse estado.**

## 1. Máquina
| Item | Valor |
|---|---|
| Sistema | Windows 10 Pro 22H2, build 19045, x64, formatado em 2026-12-07 |
| Processador | Intel Core i5-9400, 6 núcleos / 6 threads, AVX2 |
| Memória | 15,85 GiB; arquivo de paginação padrão (2,9 GB no momento) |
| GPU | Intel UHD Graphics 630, integrada; o motor é só CPU |
| Disco | SSD SATA de 240 GB, 168 GB livres |
| Python | ausente; só o atalho da Microsoft Store em `WindowsApps` |
| VC++ Redistributable | ausente; `vcruntime140.dll` e `msvcp140.dll` não estão em System32 |
| Antivírus | Microsoft Defender, proteção em tempo real ativa |

**Desvios em relação ao roteiro §6.1:**
- é Windows 10, não Windows 11;
- tem GPU integrada, mas não tem GPU dedicada, como o roteiro pede.

## 2. Instalador
- **Arquivo:** `ORAKION-AI-Professional-0.3.0.dev0-Setup.exe`, 75.990.015 bytes. O proprietário informou que vem da
  execução 48121623716 da CI.
- **SHA-256:** `4ec86d4123b0df07fc2a023d9edd5e6bb89102a67559c3c3b796e78f7a23bb41`, igual ao `SHA256SUMS` que
  acompanha o instalador. **Testado em máquina física.**
- **Ressalva de procedência:**
  - o `SHA256SUMS` veio da mesma origem do instalador, então só prova que o arquivo não foi corrompido na
    transferência;
  - `gh` não está instalado nesta máquina, por isso não foi possível confirmar aqui qual commit gerou a execução
    48121623716;
  - os binários do motor trazem as DLLs do VC++ na pasta, o que indica o commit `6ddd7fe` e não o `6b09570`
    (`6b09570` usava runtime estático).
- Hashes do instalador e de cada arquivo do motor: `03-sha256-instalador-e-motor.txt`.

## 3. Instalação sem o pacote de modelos (`/S`, silenciosa)
| Verificação | Resultado | Estado |
|---|---|---|
| Código de saída do instalador | 0, em 20,7 s | Testado em máquina física |
| Sem administrador; pasta `%LOCALAPPDATA%\Programs\ORAKION AI` | ok | Testado em máquina física |
| `orakion verify-install` | "Instalação íntegra", código 0 | Testado em máquina física |
| `orakion --version` | `ORAKION AI 0.3.0.dev0` | Testado em máquina física |
| Atalhos (menu Iniciar e área de trabalho) e registro de desinstalação (HKCU) | criados, mas com o nome do Diagnóstico corrompido (A2) | Testado em máquina física, com defeito |
| Etapa 6 (`setup --quick`) | `[engine]` gravado: 6 threads, contexto 8192, 1 modelo residente | Testado em máquina física |
| Guardian: conexão externa de teste | bloqueada (`ORK_EGRESS_BLOCKED`) | Testado em máquina física |
| **Motor: `engine\llama-server.exe --version`** | **código −1073741515 = 0xC0000135 (DLL não encontrada)** | **Falhou em máquina física (A1)** |
| `orakion diagnose`, sem `--engine` | `FAIL` pela falta de modelo, mas o motor aparece como `[OK] engine: ?` | Testado em máquina física, com defeito (A3) |

**Não executado nesta etapa:**
- mensagens da etapa 1 na interface gráfica: a instalação foi silenciosa;
- itens 3 a 8 do §6: dependem do motor e do pacote de modelos.

Relatório do diagnóstico, com o caminho do perfil substituído por `%USERPROFILE%`: `01-diagnostico-sem-pacote.{md,json}`.

## 4. Achados
### A1 — Motor não inicia sem o VC++ Redistributable (bloqueante)
Análise das tabelas de importação PE em `02-motor-importacoes-pe.txt`, feita com o script `pe-imports.ps1` desta
pasta. Faltam na pasta `engine` e também em System32:

| DLL ausente | Quem importa | Origem |
|---|---|---|
| `VCOMP140.DLL` | `ggml-base.dll` e todas as `ggml-cpu-*.dll` | runtime OpenMP do MSVC, que fica numa pasta separada do redistribuível (`...\x64\Microsoft.VC14x.OpenMP`) e não na `Microsoft.VC14x.CRT` copiada pelo `6ddd7fe` |
| `libssl-3-x64.dll`, `libcrypto-3-x64.dll` | `llama-server-impl.dll`, `llama-common.dll`, `llama-cli-impl.dll` | OpenSSL encontrado pelo CMake no runner da CI e vinculado ao build |

**Por que a CI não pegou:**
- a verificação do workflow (`.github/workflows/windows.yml`, passo "Runtime do Visual C++ junto do motor") só
  procura `msvcp`, `vcruntime` e `concrt`;
- o passo "Motor executa no Windows" roda numa imagem `windows-latest`, que já tem o VC++ Redistributable e o
  OpenSSL instalados.

**Correção sugerida, para o responsável pelo workflow:**
1. copiar também `Microsoft.VC14x.OpenMP\vcomp140.dll` para a pasta do motor;
2. compilar com `-DLLAMA_OPENSSL=OFF`, porque o servidor local escuta só em loopback e não precisa de TLS; ou então
   distribuir as DLLs do OpenSSL com a licença;
3. trocar a lista fixa por uma verificação geral: toda DLL importada precisa estar na pasta do motor ou na lista
   de DLLs do sistema (KnownDLLs, `api-ms-win-*`);
4. rodar `llama-server --version` com um `PATH` mínimo, idealmente numa imagem sem o redistribuível.

Este agente não alterou o workflow. Outra sessão está mexendo nele (`6ddd7fe`), e pelo `AGENTS.md` só uma
sessão por vez deve editar o mesmo módulo.

### A2 — Texto do instalador com codificação errada
- **O que aparece:** o atalho do menu Iniciar foi criado como `DiagnÃ³stico ORAKION.lnk`. No nome do arquivo, o
  "ó" virou dois caracteres: U+00C3 e U+00B3.
- **Causa:** `packaging/windows/installer.nsi` está em UTF-8 sem BOM. O NSIS 3 lê esse arquivo como ANSI, mesmo
  com `Unicode true`.
- **Provável efeito:** todos os textos com acento do instalador e do desinstalador, como a tela de boas-vindas, a
  de compatibilidade e a de "Seus dados", devem aparecer corrompidos. Isso ainda precisa ser confirmado na
  instalação gráfica.
- **Correção sugerida:** salvar `installer.nsi` com BOM UTF-8 ou compilar com `makensis /INPUTCHARSET UTF8`.

### A3 — O diagnóstico mostra o motor como OK quando ele não executa
- **Onde:** `LlamaCppEngine.version()` (`src/orakion/inference/llamacpp.py:64`).
- **O que acontece:** a função ignora o código de saída do processo. Com a saída vazia, devolve "?", e
  `health/check.py:34` só marca falha quando o nome do motor é "indisponível".
- **Efeito:** `orakion diagnose` diz `[OK] engine: ?` com o motor quebrado, e o roteiro §7 ("Motor ausente") não
  é acionado.
- **Correção sugerida:** tratar como falha um código de saída diferente de 0 ou uma versão vazia, e mostrar o
  código no detalhe (0xC0000135 = DLL ausente).

## 5. Novo build `f6e2224` (CI 48127765810): reverificação de A1, A2 e A3
As correções foram feitas por outra sessão. Este agente só as verificou nesta máquina, sem instalar o VC++
Redistributable nem Python.

| Verificação | Resultado | Estado |
|---|---|---|
| SHA-256 do instalador contra o `SHA256SUMS` | `f157a8b0769bb1ff7b662e3c74150bbd3037f329645b073fd06d271c4839822d`, confere | Testado em máquina física |
| **A2:** acentos na interface gráfica do instalador | corretos nas telas de boas-vindas e de compatibilidade (capturas `04-` e `05-`) | Testado em máquina física: corrigido |
| **A2:** nome do atalho | `Diagnóstico ORAKION.lnk`, com o "ó" como U+00F3 | Testado em máquina física: corrigido |
| Desinstalação silenciosa do build anterior | 3,2 s; pasta do programa removida; dados em `%LOCALAPPDATA%\OrakionAI` preservados | Testado em máquina física |
| Instalação silenciosa, sem o pacote | código 0, em 17,1 s; `verify-install` com código 0 | Testado em máquina física |
| **A1:** `llama-server.exe --version` com `PATH` só com System32 e Windows | código 0: `version: 1.1.1-dev (build 1, commit 90cbf22)`, MSVC 19.44 | Testado em máquina física: corrigido |
| **A1:** importações PE dos 34 binários do motor | nenhuma DLL ausente; `vcomp140.dll` na pasta; OpenSSL não é mais importado (`07-`) | Testado em máquina física: corrigido |
| **A3:** `orakion diagnose` | `[ok] engine: version: 1.1.1-dev …`, com a versão real e não mais "?" | Testado em máquina física |

**Ressalvas:**
- **A3:** aqui só se observou o caminho em que o motor funciona. O caminho de falha, com o código de saída
  diferente de 0, é coberto pelo teste unitário `tests/unit/test_engine_exit_code.py`, executado na CI e não
  nesta máquina.
- **Inferência:** `--version` não gera texto. A prova de inferência real nesta máquina depende do pacote de
  modelos.
- **Procedência:** a execução 48127765810 e o commit `f6e2224` foram informados pelo proprietário. Sem `gh`, esta
  máquina não confirma qual commit gerou o build.

As mensagens da etapa 1 nesta máquina estão na captura `05-`:
- Windows 64 bits ✓;
- Windows 10/11 ✓;
- Memória 16232 MB ✓;
- Processador com AVX2 ✓;
- "Pacote de modelos não encontrado ao lado do instalador (pode ser instalado depois)": esperado, porque o pacote
  ainda não estava montado.

As capturas abrangem só a janela do instalador e foram feitas por `shot-installer.ps1`. O script fecha o
instalador na tela de compatibilidade, antes de qualquer alteração no sistema.

## 6. Pacote de modelos (§5): recusado por integridade
- **Comando:** `pack build` com o `orakion.exe` instalado (build `f6e2224`) e os 4 manifestos.
- **Resultado:** código 1, `ORK_MODEL_INTEGRITY`. O pacote **não foi criado**. Detalhes em `09-pacote-modelos-hashes.txt`.

| Arquivo | SHA-256 | Estado |
|---|---|---|
| `gpt-oss-20b-MXFP4.gguf` | diverge; 73 MiB zerados em 5 faixas | download corrompido |
| `Qwen3.5-9B-Q4_K_M.gguf` | diverge; 8 MiB zerados em 1 faixa | download corrompido |
| `mmproj-F16.gguf`, `qwen2.5-1.5b-instruct-q4_k_m.gguf`, `Qwen3-Embedding-0.6B-Q8_0.gguf` | confere | íntegros |

**Conclusões:**
- Os hashes que o Hugging Face publica hoje, na revisão fixada e na revisão atual, são iguais aos dos
  manifestos. Os arquivos locais é que estão incompletos.
- **Testado em máquina física:** a recusa de um arquivo de mesmo tamanho e conteúdo diferente. Uma checagem só
  por tamanho teria aceitado esses arquivos.

## 7. Reparo dos modelos e falha de hardware no disco desta máquina
O registro completo está em `11-reparo-modelos.log`, e os scripts usados estão nesta pasta: `reparo-trechos.ps1` e
`retomar-download.ps1`. Os originais em `C:\ORAKION-Teste\modelos` não foram alterados.

| Etapa | Resultado |
|---|---|
| **Qwen3.5-9B:** cópia + download só da faixa zerada (9.043.968 bytes, HTTP 206), revisão fixada | **SHA-256 confere** (`03b74727…`) |
| **gpt-oss:** cópia + 5 faixas zeradas (78.102.528 bytes, HTTP 206) | diverge. A cópia era idêntica ao original fora das faixas: o original tinha outros buracos menores que 1 MiB, que a varredura por blocos de 1 MiB não detectou |
| **gpt-oss:** download completo com `curl` (sem `-C -`); queda da conexão em 6,79 GB; laço de retomada `-C -` (3 retomadas) | tamanho certo, mas **diverge** (`98375224…`). Os 3 pontos de retomada conferem com a origem |
| **gpt-oss:** comparação do download completo com o original e trechos de referência baixados da origem | o download completo tem 64 MiB **zerados** (MiB 7512–7557, 8227–8240 e 4 blocos no fim), onde o original estava certo. O original tem buracos onde o download completo está certo |
| **gpt-oss:** cópia do download completo + os 64 MiB baixados da origem | ainda **diverge** (`90461774…`). A suspeita é que a própria cópia tenha perdido gravações; não foi aprofundado |

### A4 — O disco desta máquina perde gravações (bloqueante para o §6)
O log de eventos do Sistema (`10-eventos-disco-sistema.txt`, com o número de série removido) registra:
- `disk` 154 "Falha na operação de E/S… devido a um erro de hardware" no Disco 0, 10 vezes;
- `disk` 153 (E/S repetida), 2 vezes;
- `Ntfs` 140 "Falha… ao liberar dados para o log de transações. Pode ocorrer dano em C:", citando o
  KINGSTON SUV500M8240G pela interface SATA;
- `WHEA-Logger` 1 "Erro fatal de hardware".

As falhas coincidem com cada corrupção observada:
- 14:20–14:23: download pelo navegador;
- 15:56: `pack build`;
- 16:14–16:22: a primeira cópia, que saiu diferente do original;
- 18:22: fim do download completo.

Os trechos corrompidos são zeros, ou seja, dados que chegaram íntegros pelo HTTPS e não foram gravados.
`Get-PhysicalDisk` mostra "Healthy", mas os contadores SMART não ficaram acessíveis sem administrador.

**Conclusões:**
- A corrupção dos modelos **não vem do ORAKION, da rede nem da origem**. A integridade do `pack build` funcionou: a
  falha foi detectada antes da instalação.
- **Medições feitas nesta máquina não servem para homologar:** um disco que perde gravações afeta o tempo de
  instalação, o carregamento por mmap, a paginação e a integridade dos dados.
- **Pendências do proprietário:**
  - teste de memória (`mdsched.exe`): adiado pelo proprietário em 2026-12-08;
  - diagnóstico do SSD, do cabo SATA e da controladora: SMART com administrador e `chkdsk C: /scan`.

## 8. Decisão do proprietário: seguir com o SSD degradado ("capacidade máxima")
Após o desligamento e religamento do PC (boot às 19:18), o proprietário decidiu continuar nesta máquina e
autorizou o uso do SSD sem restrição. Tudo daqui em diante está marcado como **"SSD degradado, capacidade
máxima"**: é **teste funcional, não homologação**.

### 8.1 Estado do SSD
**Informado pelo proprietário (CrystalDiskInfo), não coletado por este agente:**
- 792 erros não corrigíveis;
- CRC 0, o que sugere que o cabo SATA não é a causa;
- 9 setores realocados;
- 50% de vida útil restante.

**Observado por este agente depois do reinício:**
- 4 eventos `disk` 154 e eventos `Ntfs` 55 (estrutura corrompida), 98 (o volume precisa de reparo) e 130
  (reparo aplicado);
- `chkntfs C:` informa "C: com problemas";
- leitura sem cache dos GGUF falha com o **erro 483 do Windows (`ERROR_DEVICE_HARDWARE_ERROR`)** em trechos dos
  três arquivos do gpt-oss. Esses setores não podem mais ser lidos.

### 8.2 Método de integridade adotado
- **Leitura:** toda conferência de SHA-256 lê o arquivo **sem o cache do Windows** (`FILE_FLAG_NO_BUFFERING`).
  Assim, uma gravação perdida não "passa" lendo da RAM.
- **Gravação:** todas as gravações usam **write-through**.
- **Blocos ilegíveis:** são marcados e baixados da origem.
- **Scripts:** `integridade.ps1` e `montar-gptoss.ps1`, nesta pasta.

### 8.3 Configuração do Windows dedicado
Os detalhes de cada item e como desfazê-lo estão em `12-config-windows-dedicado.md`. Foram aplicados:
- verificação de disco e reparo automático na inicialização desligados;
- manutenção automática desligada;
- Windows Update pausado por 35 dias, sem reinício automático;
- plano de energia Alto desempenho, sem suspensão nem hibernação;
- exclusões no Defender, com a proteção em tempo real mantida.

O Guardian da ORAKION não foi alterado.

### 8.4 Tela azul durante a montagem do gpt-oss
**Observado por este agente:**
- **Antes da queda:** a montagem (`montar-gptoss.ps1`) baixou da origem os 146 blocos divergentes. Nesses blocos,
  a origem coincidiu com o download do navegador em 65 e com o do `curl` em 81, ou seja, cada download tinha
  trechos errados diferentes. A última linha do log é das 19:48:09, com 4.000 de 11.549 blocos gravados.
- **Queda:** tela azul relatada pelo proprietário; `MEMORY.DMP` (830 MB) gravado às 21:06:16; boot às 21:06:12.
  O código do erro não foi lido, porque o dump exige administrador.
- **Depois do reinício:**
  - o log do Sistema não tem nenhum evento anterior a 21:07, então o próprio log perdeu gravações;
  - 14.928 eventos `Ntfs` 55 (estrutura corrompida) entre 21:07 e 21:11, além de `Ntfs` 133 e de mais um `disk` 154;
  - `Get-Volume` mostra C: com estado **Warning**, e `chkntfs C:` não consegue consultar a unidade;
  - três das quatro listas de blocos gravadas antes da queda ficaram truncadas;
  - o repositório git continua íntegro: `git fsck` sem erros e branch igual ao remoto.

**Retomada:**
- o arquivo montado parcialmente e os 146 trechos baixados foram apagados, porque podem ter perdido gravações;
- as quatro fontes foram relidas sem cache, e as montagens recomeçaram do início;
- o log da montagem passou a ser gravado com write-through, para mostrar até onde ela chegou se houver outra queda.
- Scripts: `retomar-montagem.ps1` e `montar-gptoss.ps1` (versão com parâmetros), nesta pasta. O log de antes da
  queda está em `13-montagem-ate-tela-azul.log`.

### 8.5 Próximos passos
1. Montar o gpt-oss e o Qwen3.5-9B com o SHA-256 conferido sem cache, e criar o pacote com os 5 modelos.
2. Reinstalar com o pacote ao lado do instalador, pela interface gráfica, registrando as mensagens e o tempo das
   etapas.
3. O proprietário executa as medições e o "Diagnóstico ORAKION" sem esta sessão ativa.

Este README é atualizado a cada etapa.
