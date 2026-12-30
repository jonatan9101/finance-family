from typing import List, Optional
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.domain.shared.enums import ProcessingStatus, SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.persistence.database import Database, is_valid_uuid, to_datetime


class SqlSourceItemRepository(SourceItemRepository):
    """SQL implementation of SourceItemRepository enforcing household boundaries (PostgreSQL & SQLite)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, item: SourceItem) -> None:
        self.save_all([item])

    def save_all(self, items: List[SourceItem]) -> None:
        if not items:
            return
        with self.db.connect(write=True) as conn:
            query = self.db.adapt_query(
                """
                INSERT INTO source_items (
                    id, household_id, import_batch_id, source_type, sender,
                    occurred_at, original_text, extracted_text, storage_path,
                    content_hash, processing_status, line_number,
                    is_system_message, attachment_name,
                    external_message_id, media_group_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    original_text = excluded.original_text,
                    extracted_text = excluded.extracted_text,
                    storage_path = excluded.storage_path,
                    content_hash = excluded.content_hash,
                    processing_status = excluded.processing_status,
                    attachment_name = excluded.attachment_name,
                    external_message_id = excluded.external_message_id,
                    media_group_id = excluded.media_group_id;
                """
            )
            for item in items:
                is_sys_val = bool(item.is_system_message) if self.db.is_postgres else (1 if item.is_system_message else 0)
                conn.execute(
                    query,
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
                        is_sys_val,
                        item.attachment_name,
                        item.external_message_id,
                        item.media_group_id,
                        item.created_at.isoformat(),
                    ),
                )

    def get_by_id(self, household_id: str, item_id: str) -> Optional[SourceItem]:
        if self.db.is_postgres and (not is_valid_uuid(household_id) or not is_valid_uuid(item_id)):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM source_items WHERE id = ? AND household_id = ?;"
                ),
                (item_id, household_id),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def list_by_batch(self, household_id: str, batch_id: str) -> List[SourceItem]:
        if self.db.is_postgres and (not is_valid_uuid(household_id) or not is_valid_uuid(batch_id)):
            return []

        with self.db.connect() as conn:
            rows = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM source_items WHERE import_batch_id = ? AND household_id = ? "
                    "ORDER BY line_number ASC, created_at ASC;"
                ),
                (batch_id, household_id),
            ).fetchall()
        return [self._map_row(r) for r in rows]

    def find_by_content_hash(self, household_id: str, content_hash: str) -> Optional[SourceItem]:
        if not content_hash:
            return None
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM source_items WHERE household_id = ? AND content_hash = ? LIMIT 1;"
                ),
                (household_id, content_hash),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    @staticmethod
    def _escape_like(token: str) -> str:
        return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def find_by_extracted_substring(self, household_id: str, token: str) -> Optional[SourceItem]:
        if not token:
            return None
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        op = "ILIKE" if self.db.is_postgres else "LIKE"
        escaped_token = self._escape_like(token)
        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    f"SELECT * FROM source_items "
                    f"WHERE household_id = ? "
                    f"  AND source_type IN ('image', 'document', 'telegram_image', 'telegram_document') "
                    f"  AND extracted_text {op} ? ESCAPE '\\' "
                    f"LIMIT 1;"
                ),
                (household_id, f"%{escaped_token}%"),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def find_by_external_message_id(
        self, household_id: str, external_message_id: str
    ) -> Optional[SourceItem]:
        if not external_message_id:
            return None
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT * FROM source_items
                    WHERE household_id = ? AND external_message_id = ?
                    LIMIT 1;
                    """
                ),
                (household_id, external_message_id),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def find_recent_caption_by_media_group(
        self, household_id: str, media_group_id: str
    ) -> Optional[str]:
        if not media_group_id:
            return None
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT original_text FROM source_items
                    WHERE household_id = ?
                      AND media_group_id = ?
                      AND original_text IS NOT NULL
                      AND TRIM(original_text) <> ''
                    ORDER BY created_at DESC
                    LIMIT 1;
                    """
                ),
                (household_id, media_group_id),
            ).fetchone()
        if not row:
            return None
        return str(row["original_text"]).strip() or None

    def _map_row(self, row: dict) -> SourceItem:
        row_keys = row.keys() if hasattr(row, "keys") else []
        return SourceItem(
            id=str(row["id"]),
            household_id=str(row["household_id"]),
            import_batch_id=str(row["import_batch_id"]),
            source_type=SourceType(row["source_type"]),
            original_text=row["original_text"],
            sender=row["sender"],
            occurred_at=to_datetime(row["occurred_at"]),
            extracted_text=row["extracted_text"],
            storage_path=row["storage_path"],
            content_hash=row["content_hash"] or "",
            processing_status=ProcessingStatus(row["processing_status"]),
            line_number=row["line_number"],
            is_system_message=bool(row["is_system_message"]),
            attachment_name=row["attachment_name"],
            external_message_id=row["external_message_id"] if "external_message_id" in row_keys else None,
            media_group_id=row["media_group_id"] if "media_group_id" in row_keys else None,
            created_at=to_datetime(row["created_at"]),  # type: ignore[arg-type]
        )
