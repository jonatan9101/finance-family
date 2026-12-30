from datetime import datetime, timezone
from typing import Optional
from backend.app.application.ports.repositories.messaging_sync_cursor_repository import (
    MessagingSyncCursorRepository,
)
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.infrastructure.persistence.database import Database


class SqlMessagingSyncCursorRepository(MessagingSyncCursorRepository):
    """SQL implementation of MessagingSyncCursorRepository (PostgreSQL & SQLite) with monotonic updates."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_last_update_id(self, provider: MessagingProvider) -> Optional[int]:
        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    "SELECT last_update_id FROM messaging_sync_cursors WHERE provider = ?;"
                ),
                (provider.value,),
            ).fetchone()
        if not row:
            return None
        return int(row["last_update_id"])

    def save_last_update_id(self, provider: MessagingProvider, last_update_id: int) -> None:
        if last_update_id < 0:
            raise ValueError("last_update_id must be non-negative.")
        now_iso = datetime.now(timezone.utc).isoformat()
        monotonic_fn = "GREATEST" if self.db.is_postgres else "MAX"
        with self.db.connect(write=True) as conn:
            conn.execute(
                self.db.adapt_query(
                    f"""
                    INSERT INTO messaging_sync_cursors (provider, last_update_id, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT (provider) DO UPDATE SET
                        last_update_id = {monotonic_fn}(messaging_sync_cursors.last_update_id, excluded.last_update_id),
                        updated_at = excluded.updated_at;
                    """
                ),
                (provider.value, int(last_update_id), now_iso),
            )
