"""Unit tests for Database SQLite schema parity, migration SQL structure, and try_advisory_lock."""

from pathlib import Path
import sqlite3
from unittest.mock import MagicMock, patch
import pytest
from backend.app.infrastructure.persistence.database import Database


def test_sqlite_advisory_lock_mutual_exclusion_and_release() -> None:
    db = Database(":memory:")
    with db.try_advisory_lock("finance_family_telegram_poller") as first:
        assert first is True
        # Second acquisition on the same database and lock name must fail non-blocking
        with db.try_advisory_lock("finance_family_telegram_poller") as second:
            assert second is False
        # Distinct lock name must still succeed
        with db.try_advisory_lock("other_lock") as other:
            assert other is True

    # After exiting, lock is released and can be acquired again
    with db.try_advisory_lock("finance_family_telegram_poller") as third:
        assert third is True


def test_sqlite_file_advisory_lock_shared_across_database_instances(tmp_path: Path) -> None:
    db_file = str(tmp_path / "shared.db")
    db1 = Database(db_file)
    db2 = Database(db_file)

    with db1.try_advisory_lock("telegram_poller") as first:
        assert first is True
        with db2.try_advisory_lock("telegram_poller") as second:
            assert second is False

    with db2.try_advisory_lock("telegram_poller") as after_release:
        assert after_release is True


def test_advisory_lock_rejects_empty_name() -> None:
    db = Database(":memory:")
    with pytest.raises(ValueError):
        with db.try_advisory_lock("   "):
            pass


def test_postgres_advisory_lock_executes_pg_try_advisory_lock_and_unlock() -> None:
    db = Database(database_url="postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = {"acquired": True}
    mock_conn.execute.return_value = mock_cursor

    with patch("psycopg.connect", return_value=mock_conn) as mock_connect:
        with db.try_advisory_lock("finance_family_telegram_poller") as acquired:
            assert acquired is True

        mock_connect.assert_called_once()
        executed_sql = [call.args[0] for call in mock_conn.execute.call_args_list]
        assert any("pg_try_advisory_lock" in sql for sql in executed_sql)
        assert any("pg_advisory_unlock" in sql for sql in executed_sql)
        mock_conn.close.assert_called_once()


def test_sqlite_create_tables_creates_messaging_tables_and_idempotent_upgrades(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "parity.db"))
    db.create_tables()
    # Second call must be completely idempotent
    db.create_tables()

    with db.connect() as conn:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        assert "messaging_channels" in tables
        assert "messaging_sync_cursors" in tables

        source_cols = {row["name"] for row in conn.execute("PRAGMA table_info(source_items);").fetchall()}
        assert "external_message_id" in source_cols
        assert "media_group_id" in source_cols

        # CHECK read_only = 1 and provider IN ('telegram') enforced in SQLite too
        conn.execute(
            "INSERT INTO households(id, name, status, default_currency, created_at) VALUES (?, ?, ?, ?, ?);",
            ("hh-1", "Hogar", "active", "COP", "2026-12-28T00:00:00Z"),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO messaging_channels(
                    id, household_id, provider, status, read_only, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                ("ch-1", "hh-1", "telegram", "disconnected", 0, "2026-12-28T00:00:00Z", "2026-12-28T00:00:00Z"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO messaging_channels(
                    id, household_id, provider, status, read_only, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                ("ch-2", "hh-1", "whatsapp", "disconnected", 1, "2026-12-28T00:00:00Z", "2026-12-28T00:00:00Z"),
            )


def test_migration_20261229000001_contains_required_security_and_schema_clauses() -> None:
    migration_path = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261229000001_telegram_group_sync.sql"
    )
    sql = migration_path.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION public.is_household_admin" in sql
    assert "DROP POLICY IF EXISTS household_members_access ON public.household_members;" in sql
    assert "CREATE POLICY household_members_insert ON public.household_members" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS idx_import_batches_telegram_daily" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS idx_source_items_hh_ext_msg" in sql
    assert "CREATE INDEX IF NOT EXISTS idx_source_items_hh_media_group" in sql
    assert "CREATE TABLE IF NOT EXISTS public.messaging_channels" in sql
    assert "CHECK (provider IN ('telegram'))" in sql
    assert "CHECK (read_only = TRUE)" in sql
    assert "CREATE TABLE IF NOT EXISTS public.messaging_sync_cursors" in sql
    assert "ALTER TABLE public.messaging_sync_cursors ENABLE ROW LEVEL SECURITY;" in sql
