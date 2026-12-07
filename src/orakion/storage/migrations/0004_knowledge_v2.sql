-- 0004_knowledge_v2: conhecimento documental offline (M-0003): tipo extraído, observações da extração e vetores
-- semânticos locais por fragmento (float32 normalizado, ligado ao SHA-256 do modelo de embedding).
ALTER TABLE documents ADD COLUMN kind TEXT;
ALTER TABLE documents ADD COLUMN extract_notes TEXT;
ALTER TABLE documents ADD COLUMN collection TEXT;

CREATE TABLE chunk_vectors (
    chunk_id TEXT PRIMARY KEY REFERENCES document_chunks(id) ON DELETE CASCADE,
    model_sha256 TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vec BLOB NOT NULL
);
CREATE INDEX idx_chunk_vectors_model ON chunk_vectors(model_sha256);
