-- ==============================================================================
-- Migration: 20261219000001_parity_rls_and_storage.sql
-- Schema parity for source_items, missing RLS policies (accounts,
-- household_members, storage.objects), and image/webp bucket support.
-- ==============================================================================

-- 1. Schema parity on public.source_items
ALTER TABLE public.source_items
    ADD COLUMN IF NOT EXISTS line_number INT,
    ADD COLUMN IF NOT EXISTS is_system_message BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS attachment_name TEXT;

CREATE INDEX IF NOT EXISTS idx_source_items_hh_hash
    ON public.source_items(household_id, content_hash);

-- 2. Missing RLS policy on public.accounts
ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS accounts_member_access ON public.accounts;
CREATE POLICY accounts_member_access ON public.accounts
    FOR ALL
    USING (public.is_household_member(household_id))
    WITH CHECK (public.is_household_member(household_id));

-- 3. Missing RLS policy on public.household_members
ALTER TABLE public.household_members ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS household_members_access ON public.household_members;
CREATE POLICY household_members_access ON public.household_members
    FOR ALL
    USING (user_id = auth.uid() OR public.is_household_member(household_id))
    WITH CHECK (user_id = auth.uid() OR public.is_household_member(household_id));

-- 4. Private Storage bucket MIME types (include image/webp) & RLS on storage.objects
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'family-finance-files',
    'family-finance-files',
    false,
    52428800,
    ARRAY['text/plain', 'image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'application/pdf']
)
ON CONFLICT (id) DO UPDATE SET
    public = false,
    allowed_mime_types = ARRAY[
        'text/plain',
        'image/jpeg',
        'image/jpg',
        'image/png',
        'image/webp',
        'application/pdf'
    ];

-- Helper function that safely validates the leading {household_id}/... prefix
-- without failing on malformed or non-UUID object paths in other buckets.
CREATE OR REPLACE FUNCTION public.storage_object_household_allowed(object_name TEXT)
RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER
AS $$
    SELECT CASE
        WHEN object_name IS NOT NULL
         AND position('/' IN object_name) > 1
         AND split_part(object_name, '/', 1) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        THEN public.is_household_member(split_part(object_name, '/', 1)::uuid)
        ELSE FALSE
    END;
$$;

DROP POLICY IF EXISTS family_finance_files_member_access ON storage.objects;
CREATE POLICY family_finance_files_member_access ON storage.objects
    FOR ALL
    USING (
        bucket_id = 'family-finance-files'
        AND public.storage_object_household_allowed(name)
    )
    WITH CHECK (
        bucket_id = 'family-finance-files'
        AND public.storage_object_household_allowed(name)
    );
