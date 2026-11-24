-- Migration: Add family accounts table (encapsulated under Household Aggregate Root)
-- and account_id settlement reference on financial_entries.

CREATE TABLE IF NOT EXISTS accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    household_id UUID NOT NULL REFERENCES households(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL DEFAULT 'savings'
        CHECK (account_type IN ('savings', 'checking', 'cash', 'credit_card', 'digital_wallet')),
    currency TEXT NOT NULL DEFAULT 'COP',
    institution TEXT,
    last4 TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_accounts_household_id ON accounts(household_id);

ALTER TABLE financial_entries
    ADD COLUMN IF NOT EXISTS account_id UUID REFERENCES accounts(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_financial_entries_account_id ON financial_entries(account_id);

ALTER TABLE accounts ENABLE ROW LEVEL SECURITY;
