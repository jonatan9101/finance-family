from datetime import datetime
from typing import List, Optional
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.domain.shared.enums import ProcessingStatus, SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.persistence.database import Database


class SqlSourceItemRepository(SourceItemRepository):
    """SQL implementation of SourceItemRepository enforcing household boundaries."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, item: SourceItem) -> None:
        self.save_all([item])

    def save_all(self, items: List[SourceItem]) -> None:
        if not items:
            return
        conn = self.db.get_connection()
        with conn:
            for item in items:
                conn.execute(
                    """
                    INSERT INTO source_items (
                        id, household_id, import_batch_id, source_type, sender,
                        occurred_at, original_text, extracted_text, storage_path,
                        content_hash, processing_status, line_number,
                        is_system_message, attachment_name, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        extracted_text = excluded.extracted_text,
                        storage_path = excluded.storage_path,
                        processing_status = excluded.processing_status;
                    """,
                    (
                        item.id,
                        item.household_id,
                        item.import_batch_id,
                        item.source_type.value,
                        item.sender,
                        item.occurred_at.isoformat() if item.occurred_at else None,
                        item.original_text,
                        item.extracted_text,
                        item.storage_path,
                        item.content_hash,
                        item.processing_status.value,
                        item.line_number,
                        1 if item.is_system_message else 0,
                        item.attachment_name,
                        item.created_at.isoformat(),
                    ),
                )

    def get_by_id(self, household_id: str, item_id: str) -> Optional[SourceItem]:
        conn = self.db.get_connection()
        row = conn.execute(
            "SELECT * FROM source_items WHERE id = ? AND household_id = ?;",
            (item_id, household_id),
        ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def list_by_batch(self, household_id: str, batch_id: str) -> List[SourceItem]:
        conn = self.db.get_connection()
        rows = conn.execute(
            "SELECT * FROM source_items WHERE import_batch_id = ? AND household_id = ? ORDER BY line_number ASC, created_at ASC;",
            (batch_id, household_id),
        ).fetchall()
        return [self._map_row(r) for r in rows]

    def find_by_content_hash(self, household_id: str, content_hash: str) -> Optional[SourceItem]:
        if not content_hash:
            return None
        conn = self.db.get_connection()
        row = conn.execute(
            "SELECT * FROM source_items WHERE household_id = ? AND content_hash = ? LIMIT 1;",
            (household_id, content_hash),
        ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def find_by_extracted_substring(self, household_id: str, token: str) -> Optional[SourceItem]:
        if not token:
            return None
        conn = self.db.get_connection()
        row = conn.execute(
            "SELECT * FROM source_items WHERE household_id = ? AND source_type = 'image' AND extracted_text LIKE ? LIMIT 1;",
            (household_id, f"%{token}%"),
        ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def _map_row(self, row: dict) -> SourceItem:
        return SourceItem(
            id=row["id"],
            household_id=row["household_id"],
            import_batch_id=row["import_batch_id"],
            source_type=SourceType(row["source_type"]),
            original_text=row["original_text"],
            sender=row["sender"],
            occurred_at=datetime.fromisoformat(row["occurred_at"]) if row["occurred_at"] else None,
            extracted_text=row["extracted_text"],
            storage_path=row["storage_path"],
            content_hash=row["content_hash"],
            processing_status=ProcessingStatus(row["processing_status"]),
            line_number=row["line_number"],
            is_system_message=bool(row["is_system_message"]),
            attachment_name=row["attachment_name"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
