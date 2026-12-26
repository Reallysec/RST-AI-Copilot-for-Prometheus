-- Knowledge base (runbooks, conventions, distilled corrections) for RAG.
-- One row per chunk. `embedding` has no fixed width so a deployment can use
-- any embedding model; all rows must share one width (rag.py checks before
-- writing). NULL embedding = stored without an embedding model; such chunks
-- are still found by the lexical fallback.
CREATE TABLE IF NOT EXISTS rst_kb_chunks (
    chunk_id     TEXT PRIMARY KEY,
    doc_id       TEXT NOT NULL,
    chunk_index  INTEGER NOT NULL,
    title        TEXT NOT NULL,
    content      TEXT NOT NULL,
    embedding    vector,
    metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rst_kb_chunks_doc_idx ON rst_kb_chunks (doc_id, chunk_index);
CREATE INDEX IF NOT EXISTS rst_kb_chunks_source_idx ON rst_kb_chunks ((metadata->>'source_key'));
