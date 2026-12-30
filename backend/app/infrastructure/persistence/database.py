from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
import json
import sqlite3
import threading
from typing import Any, Dict, Iterator, Optional
import uuid


POSTGRES_SCHEMES = ("postgresql://", "postgres://")
_SQLITE_LOCKS_GUARD = threading.Lock()
_SQLITE_ADVISORY_LOCKS: Dict[tuple[str, str], threading.Lock] = {}


def is_postgres_url(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    lowered = value.strip().lower()
    return lowered.startswith(POSTGRES_SCHEMES)


def is_valid_uuid(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    try:
        uuid.UUID(value.strip())
        return True
    except (ValueError, AttributeError):
        return False


def to_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)


def to_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def to_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def to_json_dict(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    return json.loads(value)


class Database:
    """SQL Database manager supporting SQLite (unit tests/local fallback) and Supabase PostgreSQL (psycopg v3)."""

    def __init__(self, db_path: str = ":memory:", database_url: Optional[str] = None) -> None:
        if database_url and is_postgres_url(database_url):
            self.engine: str = "postgresql"
            self.database_url: Optional[str] = database_url.strip()
            self.db_path: str = db_path
        elif is_postgres_url(db_path):
            self.engine = "postgresql"
            self.database_url = db_path.strip()
            self.db_path = ":postgres:"
        else:
            self.engine = "sqlite"
            self.database_url = None
            self.db_path = db_path

        self._conn: Optional[sqlite3.Connection] = None

    @property
    def is_postgres(self) -> bool:
        return self.engine == "postgresql"

    @property
    def placeholder(self) -> str:
        return "%s" if self.is_postgres else "?"

    def adapt_query(self, query: str) -> str:
        """Translates '?' positional placeholders to '%s' when targeting PostgreSQL."""
        if self.is_postgres:
            return query.replace("?", "%s")
        return query

    def get_connection(self) -> Any:
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            assert self.database_url is not None
            return psycopg.connect(self.database_url, row_factory=dict_row)

        if self._conn is None or self.db_path != ":memory:":
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            if self.db_path == ":memory:":
                self._conn = conn
            return conn
        return self._conn

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[Any]:
        """Yields an active DB connection, managing transactions and closing non-memory connections cleanly."""
        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            assert self.database_url is not None
            with psycopg.connect(self.database_url, row_factory=dict_row) as conn:
                yield conn
            return

        conn = self.get_connection()
        try:
            if write:
                with conn:
                    yield conn
            else:
                yield conn
        finally:
            if self.db_path != ":memory:":
                conn.close()

    def ping(self) -> bool:
        """Executes a lightweight connectivity check against the active database engine."""
        with self.connect() as conn:
            row = conn.execute("SELECT 1 AS ok;").fetchone()
            return row is not None

    @contextmanager
    def try_advisory_lock(self, lock_name: str) -> Iterator[bool]:
        """Non-blocking exclusive advisory lock encapsulated per database engine.

        - PostgreSQL: uses a dedicated session connection with ``pg_try_advisory_lock(hashtext(%s)::bigint)``.
        - SQLite: uses a process-wide ``threading.Lock`` scoped by database path (or instance for ``:memory:``).
        """
        if not lock_name or not lock_name.strip():
            raise ValueError("lock_name must be a non-empty string")
        normalized = lock_name.strip()

        if self.is_postgres:
            import psycopg
            from psycopg.rows import dict_row

            assert self.database_url is not None
            conn = psycopg.connect(self.database_url, row_factory=dict_row, autocommit=True)
            acquired = False
            try:
                row = conn.execute(
                    "SELECT pg_try_advisory_lock(hashtext(%s)::bigint) AS acquired;",
                    (normalized,),
                ).fetchone()
                acquired = bool(row["acquired"]) if row else False
                yield acquired
            finally:
                if acquired:
                    try:
                        conn.execute(
                            "SELECT pg_advisory_unlock(hashtext(%s)::bigint);",
                            (normalized,),
                        )
                    except Exception:
                        pass
                try:
                    conn.close()
                except Exception:
                    pass
            return

        scope = f"mem:{id(self)}" if self.db_path == ":memory:" else f"file:{self.db_path}"
        key = (scope, normalized)
        with _SQLITE_LOCKS_GUARD:
            lock = _SQLITE_ADVISORY_LOCKS.get(key)
            if lock is None:
                lock = threading.Lock()
                _SQLITE_ADVISORY_LOCKS[key] = lock

        acquired = lock.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                lock.release()

    def create_tables(self) -> None:
        """Creates schema tables for SQLite. In PostgreSQL, schema is managed strictly via Supabase migrations."""
        if self.is_postgres:
            return

        with self.connect(write=True) as conn:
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
                    external_message_id TEXT,
                    media_group_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messaging_channels (
                    id TEXT PRIMARY KEY,
                    household_id TEXT NOT NULL REFERENCES households(id) ON DELETE CASCADE,
                    provider TEXT NOT NULL CHECK (provider IN ('telegram')),
                    status TEXT NOT NULL CHECK (status IN ('disconnected', 'pending_pairing', 'active', 'paused')),
                    read_only INTEGER NOT NULL DEFAULT 1 CHECK (read_only = 1),
                    external_chat_id TEXT,
                    external_chat_title TEXT,
                    pairing_code_hash TEXT,
                    pairing_expires_at TEXT,
                    linked_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(household_id, provider)
                );

                CREATE TABLE IF NOT EXISTS messaging_sync_cursors (
                    provider TEXT PRIMARY KEY CHECK (provider IN ('telegram')),
                    last_update_id INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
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
                CREATE UNIQUE INDEX IF NOT EXISTS idx_import_batches_telegram_daily
                    ON import_batches(household_id, source_type, original_filename)
                    WHERE source_type = 'telegram_text';
                CREATE UNIQUE INDEX IF NOT EXISTS idx_messaging_channels_provider_chat_active
                    ON messaging_channels(provider, external_chat_id)
                    WHERE external_chat_id IS NOT NULL AND status IN ('active', 'paused');
                CREATE INDEX IF NOT EXISTS idx_messaging_channels_pairing_hash
                    ON messaging_channels(provider, pairing_code_hash)
                    WHERE pairing_code_hash IS NOT NULL AND status = 'pending_pairing';
            """)
            # Idempotent schema upgrades for existing local SQLite databases
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(financial_entries);").fetchall()}
            if "account_id" not in cols:
                conn.execute("ALTER TABLE financial_entries ADD COLUMN account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_account ON financial_entries(account_id);")

            source_cols = {row["name"] for row in conn.execute("PRAGMA table_info(source_items);").fetchall()}
            if "external_message_id" not in source_cols:
                conn.execute("ALTER TABLE source_items ADD COLUMN external_message_id TEXT;")
            if "media_group_id" not in source_cols:
                conn.execute("ALTER TABLE source_items ADD COLUMN media_group_id TEXT;")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_source_items_hh_ext_msg
                    ON source_items(household_id, external_message_id)
                    WHERE external_message_id IS NOT NULL;
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_source_items_hh_media_group
                    ON source_items(household_id, media_group_id, created_at DESC)
                    WHERE media_group_id IS NOT NULL;
                """
            )
