from typing import List, Optional
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import ImportStatus, SourceType
from backend.app.infrastructure.persistence.database import Database, is_valid_uuid, to_datetime


class SqlImportBatchRepository(ImportBatchRepository):
    """SQL implementation of ImportBatchRepository enforcing household boundaries (PostgreSQL & SQLite)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, batch: ImportBatch) -> None:
        with self.db.connect(write=True) as conn:
            conn.execute(
                self.db.adapt_query(
                    """
                    INSERT INTO import_batches (
                        id, household_id, source_type, original_filename, status,
                        total_items, processed_items, error_summary, created_at,
                        processing_started_at, processing_completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        status = excluded.status,
                        total_items = excluded.total_items,
                        processed_items = excluded.processed_items,
                        error_summary = excluded.error_summary,
                        processing_started_at = excluded.processing_started_at,
                        processing_completed_at = excluded.processing_completed_at;
                    """
                ),
                (
                    batch.id,
                    batch.household_id,
                    batch.source_type.value,
                    batch.original_filename,
                    batch.status.value,
                    batch.total_items,
                    batch.processed_items,
                    batch.error_summary,
                    batch.created_at.isoformat(),
                    batch.processing_started_at.isoformat() if batch.processing_started_at else None,
                    batch.processing_completed_at.isoformat() if batch.processing_completed_at else None,
                ),
            )

    def get_by_id(self, household_id: str, batch_id: str) -> Optional[ImportBatch]:
        if self.db.is_postgres and (not is_valid_uuid(household_id) or not is_valid_uuid(batch_id)):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM import_batches WHERE id = ? AND household_id = ?;"
                ),
                (batch_id, household_id),
            ).fetchone()
        if not row:
            return None

        return self._map_row(row)

    def list_by_household(self, household_id: str) -> List[ImportBatch]:
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return []

        with self.db.connect() as conn:
            rows = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM import_batches WHERE household_id = ? ORDER BY created_at DESC;"
                ),
                (household_id,),
            ).fetchall()
        return [self._map_row(row) for row in rows]

    def get_by_filename(
        self, household_id: str, source_type: SourceType, original_filename: str
    ) -> Optional[ImportBatch]:
        if not original_filename:
            return None
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT * FROM import_batches
                    WHERE household_id = ?
                      AND source_type = ?
                      AND original_filename = ?
                    ORDER BY created_at DESC
                    LIMIT 1;
                    """
                ),
                (household_id, source_type.value, original_filename),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    @staticmethod
    def _map_row(row: dict) -> ImportBatch:
        return ImportBatch(
            id=str(row["id"]),
            household_id=str(row["household_id"]),
            source_type=SourceType(row["source_type"]),
            original_filename=row["original_filename"],
            status=ImportStatus(row["status"]),
            total_items=int(row["total_items"]),
            processed_items=int(row["processed_items"]),
            error_summary=row["error_summary"],
            created_at=to_datetime(row["created_at"]),  # type: ignore[arg-type]
            processing_started_at=to_datetime(row["processing_started_at"]),
            processing_completed_at=to_datetime(row["processing_completed_at"]),
        )
