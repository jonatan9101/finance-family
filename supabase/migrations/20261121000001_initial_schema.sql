-- ==============================================================================
-- Migration: 20261121000001_initial_schema.sql
-- MVP Finanzas Familiares con IA y RAG
-- ==============================================================================

-- 1. Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

-- 2. Households Table
CREATE TABLE IF NOT EXISTS public.households (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive')),
    default_currency TEXT NOT NULL DEFAULT 'COP',
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    updated_at TIMESTAMPTZ
);

-- 3. Household Members Table (Multi-tenant authorization)
CREATE TABLE IF NOT EXISTS public.household_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    user_id UUID NOT NULL,
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    UNIQUE(household_id, user_id)
);

-- 4. Import Batches Table
CREATE TABLE IF NOT EXISTS public.import_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL CHECK (source_type IN ('whatsapp_text', 'image', 'document')),
    original_filename TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'completed_with_warnings', 'failed')),
    total_items INT NOT NULL DEFAULT 0,
    processed_items INT NOT NULL DEFAULT 0,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    processing_started_at TIMESTAMPTZ,
    processing_completed_at TIMESTAMPTZ
);

-- 5. Source Items Table (Raw messages, OCR text, receipts)
CREATE TABLE IF NOT EXISTS public.source_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    import_batch_id UUID NOT NULL REFERENCES public.import_batches(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL CHECK (source_type IN ('whatsapp_text', 'image', 'document')),
    sender TEXT,
    occurred_at TIMESTAMPTZ,
    original_text TEXT NOT NULL,
    extracted_text TEXT,
    storage_path TEXT,
    content_hash TEXT,
    processing_status TEXT NOT NULL DEFAULT 'pending' CHECK (processing_status IN ('pending', 'processing', 'processed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now())
);

-- 6. Financial Entries Table (Candidates, Approved, Discarded)
CREATE TABLE IF NOT EXISTS public.financial_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    source_item_id UUID REFERENCES public.source_items(id) ON DELETE SET NULL,
    movement_type TEXT NOT NULL CHECK (movement_type IN ('income', 'expense')),
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL DEFAULT 'COP',
    transaction_date DATE NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Sin Categoría',
    review_status TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'approved', 'discarded')),
    extraction_method TEXT NOT NULL DEFAULT 'rules' CHECK (extraction_method IN ('rules', 'llm', 'hybrid', 'manual')),
    confidence NUMERIC(3, 2) NOT NULL DEFAULT 1.00 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    notes TEXT,
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    discarded_by TEXT,
    discarded_at TIMESTAMPTZ,
    discard_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    updated_at TIMESTAMPTZ
);

-- 7. RAG: Document Chunks Table
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    source_item_id UUID REFERENCES public.source_items(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    chunk_index INT NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    fts_spanish TSVECTOR GENERATED ALWAYS AS (to_tsvector('spanish', content)) STORED
);

-- 8. RAG: Document Embeddings Table (vector dimension 1536)
CREATE TABLE IF NOT EXISTS public.document_embeddings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id UUID NOT NULL REFERENCES public.document_chunks(id) ON DELETE CASCADE,
    embedding VECTOR(1536) NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now())
);

-- 9. Indexes for Multi-tenant isolation and fast lookup
CREATE INDEX IF NOT EXISTS idx_household_members_user ON public.household_members(user_id);
CREATE INDEX IF NOT EXISTS idx_import_batches_household ON public.import_batches(household_id);
CREATE INDEX IF NOT EXISTS idx_source_items_household ON public.source_items(household_id);
CREATE INDEX IF NOT EXISTS idx_source_items_batch ON public.source_items(import_batch_id);
CREATE INDEX IF NOT EXISTS idx_financial_entries_household ON public.financial_entries(household_id);
CREATE INDEX IF NOT EXISTS idx_financial_entries_status ON public.financial_entries(review_status);
CREATE INDEX IF NOT EXISTS idx_financial_entries_date ON public.financial_entries(transaction_date);
CREATE INDEX IF NOT EXISTS idx_document_chunks_household ON public.document_chunks(household_id);
CREATE INDEX IF NOT EXISTS idx_document_chunks_fts ON public.document_chunks USING GIN(fts_spanish);
CREATE INDEX IF NOT EXISTS idx_document_embeddings_chunk ON public.document_embeddings(chunk_id);

-- 10. Hybrid Search Function (Vector Similarity + Household Filter)
CREATE OR REPLACE FUNCTION match_document_chunks (
    query_embedding VECTOR(1536),
    match_threshold FLOAT,
    match_count INT,
    filter_household_id UUID
)
RETURNS TABLE (
    id UUID,
    chunk_id UUID,
    source_item_id UUID,
    content TEXT,
    metadata JSONB,
    similarity FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT
        dc.id,
        de.chunk_id,
        dc.source_item_id,
        dc.content,
        dc.metadata,
        1 - (de.embedding <=> query_embedding) AS similarity
    FROM public.document_embeddings de
    JOIN public.document_chunks dc ON de.chunk_id = dc.id
    WHERE dc.household_id = filter_household_id
      AND (1 - (de.embedding <=> query_embedding)) >= match_threshold
    ORDER BY similarity DESC
    LIMIT match_count;
$$;

-- 11. Full Text Search Function with Spanish dictionary and Household Filter
CREATE OR REPLACE FUNCTION text_search_document_chunks (
    query_text TEXT,
    match_count INT,
    filter_household_id UUID
)
RETURNS TABLE (
    id UUID,
    source_item_id UUID,
    content TEXT,
    metadata JSONB,
    rank FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT
        dc.id,
        dc.source_item_id,
        dc.content,
        dc.metadata,
        ts_rank(dc.fts_spanish, plainto_tsquery('spanish', query_text)) AS rank
    FROM public.document_chunks dc
    WHERE dc.household_id = filter_household_id
      AND dc.fts_spanish @@ plainto_tsquery('spanish', query_text)
    ORDER BY rank DESC
    LIMIT match_count;
$$;

-- 12. Storage Setup: Create private bucket for files
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'family-finance-files',
    'family-finance-files',
    false,
    52428800,
    ARRAY['text/plain', 'image/jpeg', 'image/png', 'image/jpg', 'application/pdf']
)
ON CONFLICT (id) DO NOTHING;

-- 13. Row Level Security (RLS) Enablement
ALTER TABLE public.households ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.household_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.import_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.source_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.financial_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_embeddings ENABLE ROW LEVEL SECURITY;

-- 14. Helper function to check household membership for current authenticated user
CREATE OR REPLACE FUNCTION public.is_household_member(lookup_household_id UUID)
RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.household_members
        WHERE household_id = lookup_household_id
          AND user_id = auth.uid()
    );
$$;

-- 15. RLS Policies
CREATE POLICY household_member_access ON public.households
    FOR ALL
    USING (public.is_household_member(id));

CREATE POLICY import_batches_member_access ON public.import_batches
    FOR ALL
    USING (public.is_household_member(household_id));

CREATE POLICY source_items_member_access ON public.source_items
    FOR ALL
    USING (public.is_household_member(household_id));

CREATE POLICY financial_entries_member_access ON public.financial_entries
    FOR ALL
    USING (public.is_household_member(household_id));

CREATE POLICY document_chunks_member_access ON public.document_chunks
    FOR ALL
    USING (public.is_household_member(household_id));

CREATE POLICY document_embeddings_member_access ON public.document_embeddings
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM public.document_chunks dc
            WHERE dc.id = chunk_id
              AND public.is_household_member(dc.household_id)
        )
    );
