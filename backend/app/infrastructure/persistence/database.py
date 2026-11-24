import sqlite3
from typing import Optional


class Database:
    """SQL Database manager for local development, testing, and production."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def get_connection(self) -> sqlite3.Connection:
        if self._conn is None or self.db_path != ":memory:":
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            if self.db_path == ":memory:":
                self._conn = conn
            return conn
        return self._conn

    def create_tables(self) -> None:
        conn = self.get_connection()
        with conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS households (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    default_currency TEXT NOT NULL DEFAULT 'COP',
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS household_members (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'member',
                    created_at TEXT NOT NULL,
                    UNIQUE(household_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    account_type TEXT NOT NULL DEFAULT 'savings',
                    currency TEXT NOT NULL DEFAULT 'COP',
                    institution TEXT,
                    last4 TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS import_batches (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    source_type TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    total_items INTEGER NOT NULL DEFAULT 0,
                    processed_items INTEGER NOT NULL DEFAULT 0,
                    error_summary TEXT,
                    created_at TEXT NOT NULL,
                    processing_started_at TEXT,
                    processing_completed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS source_items (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    import_batch_id TEXT NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
                    source_type TEXT NOT NULL,
                    sender TEXT,
                    occurred_at TEXT,
                    original_text TEXT NOT NULL,
                    extracted_text TEXT,
                    storage_path TEXT,
                    content_hash TEXT NOT NULL,
                    processing_status TEXT NOT NULL DEFAULT 'pending',
                    line_number INTEGER,
                    is_system_message INTEGER NOT NULL DEFAULT 0,
                    attachment_name TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS financial_entries (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL,
                    source_item_id TEXT REFERENCES source_items(id) ON DELETE SET NULL,
                    movement_type TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'COP',
                    transaction_date TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Sin Categoría',
                    review_status TEXT NOT NULL DEFAULT 'pending',
                    extraction_method TEXT NOT NULL DEFAULT 'rules',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    notes TEXT,
                    approved_by TEXT,
                    approved_at TEXT,
                    discarded_by TEXT,
                    discarded_at TEXT,
                    discard_reason TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS document_chunks (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    source_item_id TEXT NOT NULL REFERENCES source_items(id) ON DELETE CASCADE,
                    content TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    content_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_embeddings (
                    id TEXT PRIMARY KEY,
                    chunk_id TEXT NOT NULL REFERENCES document_chunks(id) ON DELETE CASCADE,
                    embedding_json TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_entries_hh ON financial_entries(household_id);
                CREATE INDEX IF NOT EXISTS idx_entries_status ON financial_entries(review_status);
                CREATE INDEX IF NOT EXISTS idx_entries_date ON financial_entries(transaction_date);
                CREATE INDEX IF NOT EXISTS idx_chunks_hh ON document_chunks(household_id);
                CREATE INDEX IF NOT EXISTS idx_accounts_hh ON accounts(household_id);
                CREATE INDEX IF NOT EXISTS idx_source_items_hh_hash ON source_items(household_id, content_hash);
            """)
            # Idempotent schema upgrade for existing local SQLite databases
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(financial_entries);").fetchall()}
            if "account_id" not in cols:
                conn.execute("ALTER TABLE financial_entries ADD COLUMN account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_account ON financial_entries(account_id);")
