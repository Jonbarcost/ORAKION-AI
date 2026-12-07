# ADR-0008 — Memória cognitiva persistente e RAG local (primeiro incremento F3)

- **Status:** Aceito (Implementada e Testada com dupla de teste; prova com motor real pendente)
- **Data:** 2026-12-07

## Decisão
- **Memória** (`memory/store.py`, migração 0002): escopos usuário/workspace/sessão; tipos fato,
  preferência, instrução e nota; procedência e confiança; escrita **somente explícita**; segredos recusados
  pelo Guardian; atualização cria versão (histórico); esquecer **apaga o conteúdo** de toda a cadeia;
  tudo auditado. Recuperação: preferências/instruções sempre; fatos somente com ≥ 2 termos em comum.
- **Base documental** (`knowledge/store.py`): texto/Markdown/código; fragmentos de até 1200 caracteres com
  sobreposição e offsets na fonte; deduplicação por SHA-256; isolamento por usuário/workspace.
- **Recuperação lexical** BM25 (SQLite FTS5) com radicalização leve pt-BR e limiar de relevância.
  Vetorial/embeddings locais: **Planejada** (não simulada).
- **Injeção segura**: trechos entram como DADOS delimitados (`<<<D1 | título>>> … <<<fim D1>>>`), com
  instrução explícita de não seguir instruções contidas neles.
- **Verificação independente de citações** (`knowledge/verify.py`): determinística, sem o modelo gerador;
  marca citações inexistentes (`fail`), frases citantes sem relação lexical (`warn`) e resposta sem citação.
  Não prova veracidade semântica (limitação declarada).
- PDF/DOCX/imagens: recusados com status Planejada.

## Pendências
- Extração automática de memórias a partir de conversas (com confirmação do usuário).
- Embeddings locais e reordenação; avaliação de RAG no LAB com documentos indexados (não só no prompt).
