-- ===============================================
-- COMPLETE DOCUMENOR-AI DATABASE SETUP
-- For: Supabase / InsForge
-- ===============================================

-- 1. CREATE TABLES (Run these FIRST on your Supabase SQL Editor)

-- Documents Table
CREATE TABLE IF NOT EXISTS documents (
  id UUID PRIMARY KEY,
  name TEXT NOT NULL,
  user_id UUID NOT NULL,
  file_type VARCHAR(10) DEFAULT 'pdf',
  file_size BIGINT DEFAULT 0,
  page_count INT DEFAULT 1,
  storage_url TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_documents_user FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS documents_user_id_idx ON documents(user_id);

-- Parent Chunks Table
CREATE TABLE IF NOT EXISTS parent_chunks (
  id UUID PRIMARY KEY,
  text TEXT NOT NULL,
  user_id UUID NOT NULL,
  document_id UUID NOT NULL,
  prev_id UUID,
  next_id UUID,
  page_number INT DEFAULT 1,
  chunk_type VARCHAR(50) DEFAULT 'paragraph',
  section_title TEXT,
  number_of_children INT DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_parent_chunks_doc FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
  CONSTRAINT fk_parent_chunks_user FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS parent_chunks_user_id_idx ON parent_chunks(user_id);
CREATE INDEX IF NOT EXISTS parent_chunks_document_id_idx ON parent_chunks(document_id);

-- Child Chunks Table (with embeddings and full-text search)
CREATE TABLE IF NOT EXISTS child_chunks (
  id UUID PRIMARY KEY,
  text TEXT NOT NULL,
  user_id UUID NOT NULL,
  document_id UUID NOT NULL,
  parent_id UUID,
  prev_id UUID,
  next_id UUID,
  page_number INT DEFAULT 1,
  chunk_type VARCHAR(50) DEFAULT 'paragraph',
  section_title TEXT,
  embedding vector(384),
  fts tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_child_chunks_doc FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
  CONSTRAINT fk_child_chunks_parent FOREIGN KEY (parent_id) REFERENCES parent_chunks(id) ON DELETE CASCADE,
  CONSTRAINT fk_child_chunks_user FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS child_chunks_user_id_idx ON child_chunks(user_id);
CREATE INDEX IF NOT EXISTS child_chunks_document_id_idx ON child_chunks(document_id);
CREATE INDEX IF NOT EXISTS child_chunks_embedding_idx ON child_chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS child_chunks_fts_idx ON child_chunks USING GIN (fts);

-- ===============================================
-- 2. CREATE RPC FUNCTIONS (Run AFTER tables exist)
-- ===============================================

-- Hybrid Search RPC (Vector + Full-Text Search)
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
  similarity float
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
    -- Semantic (70%) + Keyword (30%) scoring
    (1 - (cc.embedding <=> query_embedding)) * 0.7 
    + 
    COALESCE(ts_rank(cc.fts, websearch_to_tsquery('english', query_text)), 0) * 0.3
    AS similarity
  FROM child_chunks cc
  WHERE cc.user_id = filter_user_id
    AND (filter_document_id IS NULL OR cc.document_id = filter_document_id)
    AND (
      cc.fts @@ websearch_to_tsquery('english', query_text) 
      OR 
      (cc.embedding <=> query_embedding) < 0.6
    )
  ORDER BY similarity DESC
  LIMIT match_count;
END;
$$;

-- Vector Search RPC (by user only)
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

-- Vector Search RPC (by user + document)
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

-- ===============================================
-- 3. VERIFICATION QUERIES (Check if working)
-- ===============================================

-- Check table exists
SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'child_chunks');

-- Check if data exists
SELECT COUNT(*) as chunk_count FROM child_chunks;
SELECT COUNT(*) as doc_count FROM documents;

-- Check RPC functions exist
SELECT routine_name FROM information_schema.routines 
WHERE routine_name IN ('match_child_chunks_hybrid', 'match_child_chunks', 'match_child_chunks_by_doc');

-- ===============================================
-- 4. TEST QUERIES (After inserting data)
-- ===============================================

-- Test vector search
-- SELECT * FROM match_child_chunks(
--   '[0.1, 0.2, 0.3, ...]'::vector(384),
--   5,
--   'a84080ee-b3d3-4269-bb8a-ff3887a90edb'
-- );

-- Test hybrid search
-- SELECT * FROM match_child_chunks_hybrid(
--   '[0.1, 0.2, 0.3, ...]'::vector(384),
--   'six sigma',
--   5,
--   'a84080ee-b3d3-4269-bb8a-ff3887a90edb'
-- );

-- ===============================================
-- 5. SAMPLE INSERT (For testing)
-- ===============================================

-- INSERT INTO documents (id, name, user_id, file_type, page_count)
-- VALUES (
--   '550e8400-e29b-41d4-a716-446655440000',
--   'Test Document.pdf',
--   'a84080ee-b3d3-4269-bb8a-ff3887a90edb',
--   'pdf',
--   10
-- );

-- INSERT INTO child_chunks (id, text, user_id, document_id, page_number, chunk_type, embedding)
-- VALUES (
--   '550e8400-e29b-41d4-a716-446655440001',
--   'This is a sample chunk about six sigma methodology.',
--   'a84080ee-b3d3-4269-bb8a-ff3887a90edb',
--   '550e8400-e29b-41d4-a716-446655440000',
--   1,
--   'paragraph',
--   '[0.1, 0.2, 0.3, ... 384 values]'::vector(384)
-- );

-- ===============================================
-- 6. CLEANUP (If needed)
-- ===============================================

-- DROP TABLE IF EXISTS child_chunks CASCADE;
-- DROP TABLE IF EXISTS parent_chunks CASCADE;
-- DROP TABLE IF EXISTS documents CASCADE;
-- DROP FUNCTION IF EXISTS match_child_chunks_hybrid CASCADE;
-- DROP FUNCTION IF EXISTS match_child_chunks CASCADE;
-- DROP FUNCTION IF EXISTS match_child_chunks_by_doc CASCADE;
