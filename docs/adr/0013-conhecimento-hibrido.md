# ADR-0013 — Conhecimento documental offline com recuperação híbrida

- Status: Aceita (M-0003, v0.3.0.dev0)
- Substitui parcialmente: ADR-0008 (só lexical, só texto)

## Decisão
1. **Extração local** (sem serviços externos), em `knowledge/extract.py`:
   - PDF (pypdf, uma seção por página);
   - Word .docx (python-docx: títulos, listas e tabelas);
   - Excel .xlsx (openpyxl: uma seção por planilha, cada linha como "coluna: valor");
   - CSV/TSV (delimitador detectado, blocos de 40 linhas com o cabeçalho);
   - JSON (caminho = valor);
   - Markdown/TXT/RST, logs, configuração e código-fonte (o "#" de comentário não vira título).
   - Diretórios inteiros, ignorando ocultos e pastas de build, com relatório de falhas por arquivo.
   - Arquivos corrompidos ou protegidos dão erro claro sem interromper o resto.
2. **Formatos fora do escopo, com mensagem clara:**
   - PDF digitalizado: OCR não incluído.
   - .doc/.xls/.ppt antigos.
   - Imagens: entram pela conversa com o modelo de visão; indexação de imagens na base: Planejada.
3. **Busca semântica local:**
   - Modelo de embedding próprio com papel `embedding`: Qwen3-Embedding-0.6B Q8_0, Apache-2.0, 610 MiB,
     SHA-256 verificado na origem.
   - Servido por llama.cpp (`--embedding --pooling last`) só em loopback, iniciado sob demanda e encerrado após
     5 min ocioso.
   - Vetores float32 normalizados no SQLite (`chunk_vectors`), ligados ao SHA-256 do modelo.
   - Trocar o modelo recalcula os vetores.
   - Modelos de embedding nunca atendem conversa nem podem ser selecionados para isso.
4. **Recuperação híbrida:**
   - BM25 (FTS5, com limiar de termos em comum) + cosseno (≥ 0,45), fundidos por Reciprocal Rank Fusion (k = 60).
   - Cada trecho informa o método (lexical, semântica, híbrida), a similaridade e o título da seção
     (página/planilha/linhas), para citação verificável.
   - Sem modelo de embedding, a busca é só lexical, e o estado é informado (`orakion docs status`).
5. Conteúdo recuperado continua sendo DADO, delimitado, nunca instrução.

## Validação com documentos reais (scripts/validate_knowledge.py)

### Corpus
15 arquivos reais:
- documentação do llama.cpp;
- PDF de artigo USENIX de exemplo;
- PDF digitalizado sem texto;
- ADRs convertidos para DOCX/PDF;
- relatório da elevação em PDF;
- resultados do LAB em XLSX/CSV;
- log real do llama-server;
- código-fonte.

### Resultado
Acerto em 4 sobre 14 perguntas: **lexical 10, híbrida 13**:
- literais: 6 e 7 de 8;
- paráfrases: 4 e 6 de 6.

Detalhes em `docs/reports/evidence/m0003/conhecimento-validacao.json`.

**Desempenho:**
- Ingestão com embeddings de 240 fragmentos: 115 s em 4 vCPU.
- Consulta híbrida: ~110–270 ms.

**Correção registrada:** a primeira execução deu 9 e 12. Um padrão do próprio validador ("segunda passada") não
casava com a quebra de linha do PDF; o padrão foi corrigido para `segunda\s+passada`. Na mesma rodada, comentários de
código deixaram de virar títulos.

**Falha restante:** "Quantas threads o motor usou?" (resposta no log, "n_threads = 4"). Nem a busca lexical (um só
termo em comum) nem a semântica a encontram.

### Limitação
As perguntas foram escritas por quem conhece o corpus. Isso indica funcionamento, não qualidade geral; um conjunto
de perguntas independente fica para o LAB.
