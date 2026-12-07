-- 0003_memory_v2: memória cognitiva permanente (M-0003).
-- Tipos cognitivos, curadoria (propostas pendentes nunca entram no contexto), versionamento, verificação,
-- validade temporal e proveniência. Reconstrói a tabela preservando todas as linhas e o histórico.
PRAGMA defer_foreign_keys = ON;

DROP TRIGGER IF EXISTS memories_ai;
DROP TRIGGER IF EXISTS memories_ad;
DROP TRIGGER IF EXISTS memories_au;
DROP TABLE IF EXISTS memories_fts;

CREATE TABLE memories_v2 (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
    scope TEXT NOT NULL CHECK (scope IN ('user', 'workspace', 'session')),
    memory_type TEXT NOT NULL DEFAULT 'semantica'
        CHECK (memory_type IN ('contextual', 'episodica', 'semantica', 'procedimental', 'pessoal', 'projeto')),
    kind TEXT NOT NULL CHECK (kind IN ('fact', 'preference', 'instruction', 'note', 'problem', 'solution',
                                       'procedure', 'strategy', 'result', 'correction', 'experience')),
    project TEXT,
    content TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('user_explicit', 'message', 'document', 'import',
                                                     'ai_proposed', 'correction', 'experience')),
    source_ref TEXT,
    evidence TEXT,
    confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0 AND confidence <= 1),
    verification TEXT NOT NULL DEFAULT 'user_confirmed'
        CHECK (verification IN ('unverified', 'user_confirmed', 'verified')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'pending', 'rejected', 'superseded', 'outdated', 'forgotten')),
    supersedes TEXT REFERENCES memories_v2(id),
    version INTEGER NOT NULL DEFAULT 1,
    valid_from TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0
);

INSERT INTO memories_v2(id, user_id, workspace_id, session_id, scope, memory_type, kind, content, source_type,
                        source_ref, confidence, verification, status, supersedes, version, valid_from, created_at,
                        updated_at, expires_at)
SELECT id, user_id, workspace_id, session_id, scope,
       CASE kind WHEN 'preference' THEN 'pessoal' WHEN 'instruction' THEN 'procedimental'
                 WHEN 'note' THEN 'contextual' ELSE 'semantica' END,
       kind, content, source_type, source_ref, confidence,
       CASE source_type WHEN 'user_explicit' THEN 'user_confirmed' ELSE 'unverified' END,
       status, supersedes, 1, created_at, created_at, updated_at, expires_at
FROM memories;

DROP TABLE memories;
ALTER TABLE memories_v2 RENAME TO memories;

-- versão = posição na cadeia de substituições
WITH RECURSIVE chain(id, v) AS (
    SELECT id, 1 FROM memories WHERE supersedes IS NULL
    UNION ALL
    SELECT m.id, chain.v + 1 FROM memories m JOIN chain ON m.supersedes = chain.id
)
UPDATE memories SET version = (SELECT v FROM chain WHERE chain.id = memories.id);

CREATE INDEX idx_memories_user ON memories(user_id, status, scope);
CREATE INDEX idx_memories_type ON memories(user_id, memory_type, status);

CREATE VIRTUAL TABLE memories_fts USING fts5(
    content, content='memories', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2'
);
INSERT INTO memories_fts(memories_fts) VALUES ('rebuild');
CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
END;
CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
END;
CREATE TRIGGER memories_au AFTER UPDATE OF content ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
    INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
END;
