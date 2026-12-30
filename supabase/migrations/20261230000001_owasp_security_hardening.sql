-- ==============================================================================
-- Migration: 20261230000001_owasp_security_hardening.sql
-- OWASP Hardening:
-- 1. Pin search_path = public on all SECURITY DEFINER & RPC helper functions (CWE-426).
-- 2. Enforce ADMIN-only RLS for INSERT/UPDATE/DELETE on public.accounts and public.households.
-- 3. Restrict direct column-level access to messaging_channels.pairing_code_hash
--    for anon/authenticated roles (prevents non-admin hash reads via PostgREST).
-- ==============================================================================

-- 1. Harden SECURITY DEFINER & SQL helper functions with explicit SET search_path = public
CREATE OR REPLACE FUNCTION public.is_household_member(lookup_household_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.household_members
        WHERE household_id = lookup_household_id
          AND user_id = auth.uid()
    );
$$;

CREATE OR REPLACE FUNCTION public.storage_object_household_allowed(object_name TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT CASE
        WHEN object_name IS NOT NULL
         AND position('/' IN object_name) > 1
         AND split_part(object_name, '/', 1) ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        THEN public.is_household_member(split_part(object_name, '/', 1)::uuid)
        ELSE FALSE
    END;
$$;

ALTER FUNCTION public.match_document_chunks(VECTOR(1536), FLOAT, INT, UUID)
    SET search_path = public, extensions;

ALTER FUNCTION public.text_search_document_chunks(TEXT, INT, UUID)
    SET search_path = public;

-- 2. Harden public.accounts RLS: members may SELECT, only ADMIN may INSERT/UPDATE/DELETE
ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS accounts_member_access ON public.accounts;
DROP POLICY IF EXISTS accounts_select ON public.accounts;
DROP POLICY IF EXISTS accounts_insert ON public.accounts;
DROP POLICY IF EXISTS accounts_update ON public.accounts;
DROP POLICY IF EXISTS accounts_delete ON public.accounts;

CREATE POLICY accounts_select ON public.accounts
    FOR SELECT
    USING (public.is_household_member(household_id));

CREATE POLICY accounts_insert ON public.accounts
    FOR INSERT
    WITH CHECK (public.is_household_admin(household_id));

CREATE POLICY accounts_update ON public.accounts
    FOR UPDATE
    USING (public.is_household_admin(household_id))
    WITH CHECK (public.is_household_admin(household_id));

CREATE POLICY accounts_delete ON public.accounts
    FOR DELETE
    USING (public.is_household_admin(household_id));

-- 3. Harden public.households RLS: members may SELECT, only ADMIN may UPDATE/DELETE
ALTER TABLE public.households ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS household_member_access ON public.households;
DROP POLICY IF EXISTS households_select ON public.households;
DROP POLICY IF EXISTS households_update ON public.households;
DROP POLICY IF EXISTS households_delete ON public.households;

CREATE POLICY households_select ON public.households
    FOR SELECT
    USING (public.is_household_member(id));

CREATE POLICY households_update ON public.households
    FOR UPDATE
    USING (public.is_household_admin(id))
    WITH CHECK (public.is_household_admin(id));

CREATE POLICY households_delete ON public.households
    FOR DELETE
    USING (public.is_household_admin(id));

-- 4. Column-level protection: hide pairing_code_hash from direct PostgREST SELECT by anon/authenticated
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE SELECT (pairing_code_hash) ON public.messaging_channels FROM authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE SELECT (pairing_code_hash) ON public.messaging_channels FROM anon;
    END IF;
END
$$;
