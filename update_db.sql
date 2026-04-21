-- 0. Update embedding column to 384 dimensions (for lightweight local models)
ALTER TABLE child_chunks ALTER COLUMN embedding TYPE vector(384);

-- 1. Add Full-Text Search (tsvector) column to child_chunks
-- This column is automatically generated based on the 'text' column.
ALTER TABLE child_chunks 
ADD COLUMN IF NOT EXISTS fts tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED;

-- 2. Create a Generalized Inverted Index (GIN) for lighting-fast text search
CREATE INDEX IF NOT EXISTS child_chunks_fts_idx ON child_chunks USING GIN (fts);

-- 3. Replace the existing Hybrid Search RPC with one that uses True BM25 scoring
CREATE OR REPLACE FUNCTION match_child_chunks_hybrid(
  query_embedding vector(384),
  query_text text,
  match_count int,
  filter_user_id uuid,
  filter_document_id uuid default null
) RETURNS TABLE (
  id uuid,
  text text,
  user_id uuid,
  document_id uuid,
  parent_id uuid,
  page_number int,
  chunk_type text,
  section_title text,
  similarity float -- This will now be a combined score (Vector + FTS)
)
LANGUAGE plpgsql
AS $$
BEGIN
  RETURN QUERY
  SELECT
    cc.id,
    cc.text,
    cc.user_id,
    cc.document_id,
    cc.parent_id,
    cc.page_number,
    cc.chunk_type,
    cc.section_title,
    -- Compute Semantic Similarity (Cosine Distance scaled to 0-1)
    (1 - (cc.embedding <=> query_embedding)) * 0.7 
    + 
    -- Compute Keyword Relevance (ts_rank) using Websearch
    -- Scaled dynamically
    COALESCE(ts_rank(cc.fts, websearch_to_tsquery('english', query_text)), 0) * 0.3
    AS similarity
  FROM child_chunks cc
  WHERE cc.user_id = filter_user_id
    AND (filter_document_id IS NULL OR cc.document_id = filter_document_id)
    -- Filter to ensure it has AT LEAST some relevance (either vector distance < 0.5 or contains keyword)
    AND (
      cc.fts @@ websearch_to_tsquery('english', query_text) 
      OR 
      (cc.embedding <=> query_embedding) < 0.6
    )
  ORDER BY similarity DESC
  LIMIT match_count;
END;
$$;

-- 4. Vector Search RPC (384 dims)
CREATE OR REPLACE FUNCTION match_child_chunks(
  query_embedding vector(384),
  match_count int,
  filter_user_id uuid
) RETURNS TABLE (
  id uuid, text text, user_id uuid, document_id uuid, parent_id uuid, page_number int, chunk_type text, section_title text, similarity float
) LANGUAGE plpgsql AS $$
BEGIN
  RETURN QUERY
  SELECT cc.id, cc.text, cc.user_id, cc.document_id, cc.parent_id, cc.page_number, cc.chunk_type, cc.section_title, 1 - (cc.embedding <=> query_embedding) as similarity
  FROM child_chunks cc
  WHERE cc.user_id = filter_user_id
  ORDER BY cc.embedding <=> query_embedding
  LIMIT match_count;
END;
$$;

-- 5. Document-Filtered Vector Search RPC (384 dims)
CREATE OR REPLACE FUNCTION match_child_chunks_by_doc(
  query_embedding vector(384),
  match_count int,
  filter_user_id uuid,
  filter_document_id uuid
) RETURNS TABLE (
  id uuid, text text, user_id uuid, document_id uuid, parent_id uuid, page_number int, chunk_type text, section_title text, similarity float
) LANGUAGE plpgsql AS $$
BEGIN
  RETURN QUERY
  SELECT cc.id, cc.text, cc.user_id, cc.document_id, cc.parent_id, cc.page_number, cc.chunk_type, cc.section_title, 1 - (cc.embedding <=> query_embedding) as similarity
  FROM child_chunks cc
  WHERE cc.user_id = filter_user_id AND cc.document_id = filter_document_id
  ORDER BY cc.embedding <=> query_embedding
  LIMIT match_count;
END;
$$;
