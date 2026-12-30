-- ==============================================================================
-- Migration: 20261229000001_telegram_group_sync.sql
-- Telegram Group Sync (read-only passive ingestion), RBAC admin backfill,
-- hardened RLS on household_members (CRÍTICO-02), messaging_channels and
-- messaging_sync_cursors, and deduplication/album indexes on source_items.
-- ==============================================================================

-- 1. Deterministic backfill: ensure every existing household has at least one 'admin'
WITH households_without_admin AS (
    SELECT h.id AS household_id
    FROM public.households h
    WHERE NOT EXISTS (
        SELECT 1
        FROM public.household_members hm
        WHERE hm.household_id = h.id
          AND hm.role = 'admin'
    )
),
oldest_members AS (
    SELECT DISTINCT ON (hm.household_id) hm.id AS member_row_id
    FROM public.household_members hm
    JOIN households_without_admin hwa ON hwa.household_id = hm.household_id
    ORDER BY hm.household_id, hm.created_at ASC, hm.id ASC
)
UPDATE public.household_members hm
SET role = 'admin'
FROM oldest_members om
WHERE hm.id = om.member_row_id;

-- 2. Helper functions for RLS (SECURITY DEFINER avoids RLS visibility blindspots)
CREATE OR REPLACE FUNCTION public.is_household_admin(target_household_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.household_members
        WHERE household_id = target_household_id
          AND user_id = auth.uid()
          AND role = 'admin'
    );
$$;

CREATE OR REPLACE FUNCTION public.household_has_any_members(target_household_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.household_members
        WHERE household_id = target_household_id
    );
$$;

-- 3. Close CRÍTICO-02: replace overly permissive household_members RLS policy
ALTER TABLE public.household_members ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS household_members_access ON public.household_members;
DROP POLICY IF EXISTS household_members_select ON public.household_members;
DROP POLICY IF EXISTS household_members_insert ON public.household_members;
DROP POLICY IF EXISTS household_members_update ON public.household_members;
DROP POLICY IF EXISTS household_members_delete ON public.household_members;

CREATE POLICY household_members_select ON public.household_members
    FOR SELECT
    USING (
        user_id = auth.uid()
        OR public.is_household_member(household_id)
    );

CREATE POLICY household_members_insert ON public.household_members
    FOR INSERT
    WITH CHECK (
        public.is_household_admin(household_id)
        OR (
            user_id = auth.uid()
            AND NOT public.household_has_any_members(household_id)
        )
    );

CREATE POLICY household_members_update ON public.household_members
    FOR UPDATE
    USING (public.is_household_admin(household_id))
    WITH CHECK (public.is_household_admin(household_id));

CREATE POLICY household_members_delete ON public.household_members
    FOR DELETE
    USING (public.is_household_admin(household_id));

-- 4. Extend source_type CHECK constraints on import_batches and source_items
DO $$
DECLARE
    constraint_rec RECORD;
BEGIN
    FOR constraint_rec IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'public.import_batches'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) ILIKE '%source_type%'
    LOOP
        EXECUTE format('ALTER TABLE public.import_batches DROP CONSTRAINT IF EXISTS %I;', constraint_rec.conname);
    END LOOP;
END
$$;

ALTER TABLE public.import_batches
    ADD CONSTRAINT import_batches_source_type_check
    CHECK (source_type IN (
        'whatsapp_text',
        'image',
        'document',
        'telegram_text',
        'telegram_image',
        'telegram_document'
    ));

CREATE UNIQUE INDEX IF NOT EXISTS idx_import_batches_telegram_daily
    ON public.import_batches (household_id, source_type, original_filename)
    WHERE source_type = 'telegram_text';

DO $$
DECLARE
    constraint_rec RECORD;
BEGIN
    FOR constraint_rec IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'public.source_items'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) ILIKE '%source_type%'
    LOOP
        EXECUTE format('ALTER TABLE public.source_items DROP CONSTRAINT IF EXISTS %I;', constraint_rec.conname);
    END LOOP;
END
$$;

ALTER TABLE public.source_items
    ADD CONSTRAINT source_items_source_type_check
    CHECK (source_type IN (
        'whatsapp_text',
        'image',
        'document',
        'telegram_text',
        'telegram_image',
        'telegram_document'
    ));

-- 5. Add deduplication and media group columns/indexes to source_items
ALTER TABLE public.source_items
    ADD COLUMN IF NOT EXISTS external_message_id TEXT,
    ADD COLUMN IF NOT EXISTS media_group_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_source_items_hh_ext_msg
    ON public.source_items (household_id, external_message_id)
    WHERE external_message_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_source_items_hh_media_group
    ON public.source_items (household_id, media_group_id, created_at DESC)
    WHERE media_group_id IS NOT NULL;

-- 6. Create public.messaging_channels (encapsulated within Household aggregate)
CREATE TABLE IF NOT EXISTS public.messaging_channels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES public.households(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('telegram')),
    status TEXT NOT NULL CHECK (status IN ('disconnected', 'pending_pairing', 'active', 'paused')),
    read_only BOOLEAN NOT NULL DEFAULT TRUE CHECK (read_only = TRUE),
    external_chat_id TEXT,
    external_chat_title TEXT,
    pairing_code_hash TEXT,
    pairing_expires_at TIMESTAMPTZ,
    linked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    CONSTRAINT uq_messaging_channels_household_provider UNIQUE (household_id, provider)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_messaging_channels_provider_chat_active
    ON public.messaging_channels (provider, external_chat_id)
    WHERE external_chat_id IS NOT NULL AND status IN ('active', 'paused');

CREATE INDEX IF NOT EXISTS idx_messaging_channels_pairing_hash
    ON public.messaging_channels (provider, pairing_code_hash)
    WHERE pairing_code_hash IS NOT NULL AND status = 'pending_pairing';

ALTER TABLE public.messaging_channels ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS messaging_channels_select ON public.messaging_channels;
DROP POLICY IF EXISTS messaging_channels_insert ON public.messaging_channels;
DROP POLICY IF EXISTS messaging_channels_update ON public.messaging_channels;
DROP POLICY IF EXISTS messaging_channels_delete ON public.messaging_channels;

CREATE POLICY messaging_channels_select ON public.messaging_channels
    FOR SELECT
    USING (public.is_household_member(household_id));

CREATE POLICY messaging_channels_insert ON public.messaging_channels
    FOR INSERT
    WITH CHECK (public.is_household_admin(household_id));

CREATE POLICY messaging_channels_update ON public.messaging_channels
    FOR UPDATE
    USING (public.is_household_admin(household_id))
    WITH CHECK (public.is_household_admin(household_id));

CREATE POLICY messaging_channels_delete ON public.messaging_channels
    FOR DELETE
    USING (public.is_household_admin(household_id));

-- 7. Create public.messaging_sync_cursors (technical cursor table, backend-only)
CREATE TABLE IF NOT EXISTS public.messaging_sync_cursors (
    provider TEXT PRIMARY KEY CHECK (provider IN ('telegram')),
    last_update_id BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now())
);

-- RLS enabled with no policies for anon/authenticated: accessible exclusively via backend service/server role
ALTER TABLE public.messaging_sync_cursors ENABLE ROW LEVEL SECURITY;
