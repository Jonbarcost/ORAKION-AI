# Instalação no Windows 11 x64 — ORAKION AI Professional 0.3.0.dev0 (experimental)

> **Estado:** o instalador é gerado pela CI Windows (GitHub Actions, `windows-latest`). Ele **ainda não foi validado
> em um computador físico**. Resultados da CI são "gerados/testados em CI", não "homologados".
> A homologação exige o roteiro da seção 6 executado numa máquina real.

## 1. Requisitos
| Item | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 10/11 64 bits | Windows 11 x64 |
| Memória | 8 GB (somente perfil Lite) | 16 GB |
| Processador | x64 (com AVX2 é bem mais rápido) | 8 núcleos com AVX2 |
| Disco | 1,5 GB (aplicativo + motor) + modelos | SSD, 30 GB livres |
| GPU | não é necessária | — |
| Internet | **não é usada** | — |

## 2. O que distribuir
```
ORAKION-AI-Professional-0.3.0.dev0-Setup.exe
ORAKION-Modelos\            ← pacote offline de modelos, montado pelo proprietário (seção 5)
    pack.json  SHA256SUMS  manifests\
    gpt-oss-20b-MXFP4.gguf               (principal experimental, ~12 GB)
    Qwen3.5-9B-Q4_K_M.gguf + mmproj-F16.gguf (complementar experimental: visão e contingência)
    qwen2.5-1.5b-instruct-q4_k_m.gguf    (Lite/contingência, sem ferramentas)
    Qwen3-Embedding-0.6B-Q8_0.gguf       (busca semântica nos documentos)
```
Os modelos não vão no `.exe`: somam ~20 GB e não cabem nos limites de um release. O instalador procura
`ORAKION-Modelos` **ao lado do .exe**.

## 3. As 7 etapas do instalador
1. **Compatibilidade:** Windows 64 bits, versão, memória física, AVX2 e pacote de modelos. Se o mínimo não for
   atendido, o instalador encerra sem alterar nada.
2. **Diretório:** padrão `%LOCALAPPDATA%\Programs\ORAKION AI`, por usuário e sem administrador.
3. **Componentes:** aplicativo, interface, ORAK, logo oficial e motor llama.cpp.
4. **Integridade:** `orakion verify-install` confere o SHA-256 de cada arquivo instalado contra o manifesto do
   build e aborta se algo divergir.
5. **Modelos:** cópia do pacote e conferência do SHA-256 de cada modelo. Com ~20 GB, leva vários minutos.
6. **Inicialização:** `orakion setup --quick` identifica o hardware, ajusta threads e contexto, registra os
   modelos e roda o diagnóstico.
7. **Conclusão:** atalhos (ORAKION AI, Diagnóstico ORAKION, Desinstalar) e registro de desinstalação.

Se a etapa 6 não concluir, a **primeira abertura** do aplicativo repete a preparação numa janela própria,
conduzida pelo ORAK. A janela mostra cada etapa real e oferece "Tentar novamente" ou "Continuar mesmo assim".

## 4. Onde ficam os dados
- Dados, configuração, memória e documentos: `%LOCALAPPDATA%\OrakionAI`.
  A pasta de segredos tem ACL restrita ao usuário (icacls).
- Diagnósticos: `%LOCALAPPDATA%\OrakionAI\logs\diagnostics`.
- A desinstalação pergunta se os dados devem ser mantidos.

## 5. Montar o pacote de modelos (proprietário)
```
orakion pack build ORAKION-Modelos --source <pasta com os GGUF> \
    models/manifests/gpt-oss-20b-mxfp4.json models/manifests/qwen3.5-9b-q4_k_m.json \
    models/manifests/qwen2.5-1.5b-instruct-q4_k_m.json models/manifests/qwen3-embedding-0.6b-q8_0.json
orakion pack verify ORAKION-Modelos          # SHA-256 completo
```
Os hashes esperados estão nos manifestos versionados. Um arquivo diferente é recusado.

## 6. Roteiro de validação em máquina física (necessário para homologar)
1. Instalar num Windows 11 x64 com 16 GB e sem GPU dedicada, com o pacote ao lado do instalador.
2. Anotar o tempo de cada etapa e as mensagens da etapa 1.
3. Abrir a ORAKION AI e conferir:
   - a barra de status mostra "● Pronto" e "Offline";
   - o seletor de modelo lista os modelos.
4. Conversar no modo Instantâneo e no Equilibrado:
   - medir o tempo até a primeira palavra e a velocidade (aparece na barra de status);
   - observar a memória no Gerenciador de Tarefas: nenhum uso de arquivo de paginação sustentado.
5. Conhecimento: adicionar um PDF, um .docx e uma .xlsx reais e perguntar algo com resposta neles; a resposta deve
   citar [D1] com a página, a seção ou a planilha.
6. Memória: ensinar "lembre que …", corrigir, exportar e esquecer.
7. Executar "Diagnóstico ORAKION" e guardar o relatório gerado.
8. Desinstalar mantendo os dados; reinstalar; confirmar que memória e documentos continuam.

Envie os relatórios de diagnóstico e as anotações: são a evidência para promover de "testado em CI" a "homologado".

## 7. Problemas comuns
| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "Motor ausente" na barra de status | antivírus bloqueou `llama-server.exe` | restaurar o arquivo e adicionar exceção; rodar o Diagnóstico |
| Respostas muito lentas | pouca RAM livre (o modelo foi para modo mapeado) | fechar programas pesados; usar o modo Instantâneo |
| "Resposta resumida" | o raciocínio excedeu o orçamento de tempo | esperado em máquinas lentas; usar o modo Profundo para análises longas |
| Busca só por palavras | modelo de embedding ausente no pacote | incluir `Qwen3-Embedding-0.6B-Q8_0.gguf` e rodar `orakion docs reindex` |
