from datetime import datetime
from typing import List, Optional
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import ImportStatus, SourceType
from backend.app.infrastructure.persistence.database import Database


class SqlImportBatchRepository(ImportBatchRepository):
    """SQL implementation of ImportBatchRepository enforcing household boundaries."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, batch: ImportBatch) -> None:
        conn = self.db.get_connection()
        with conn:
            conn.execute(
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
                """,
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
        conn = self.db.get_connection()
        row = conn.execute(
            "SELECT * FROM import_batches WHERE id = ? AND household_id = ?;",
            (batch_id, household_id),
        ).fetchone()
        if not row:
            return None

        return ImportBatch(
            id=row["id"],
            household_id=row["household_id"],
            source_type=SourceType(row["source_type"]),
            original_filename=row["original_filename"],
            status=ImportStatus(row["status"]),
            total_items=row["total_items"],
            processed_items=row["processed_items"],
            error_summary=row["error_summary"],
            created_at=datetime.fromisoformat(row["created_at"]),
            processing_started_at=datetime.fromisoformat(row["processing_started_at"]) if row["processing_started_at"] else None,
            processing_completed_at=datetime.fromisoformat(row["processing_completed_at"]) if row["processing_completed_at"] else None,
        )

    def list_by_household(self, household_id: str) -> List[ImportBatch]:
        conn = self.db.get_connection()
        rows = conn.execute(
            "SELECT * FROM import_batches WHERE household_id = ? ORDER BY created_at DESC;",
            (household_id,),
        ).fetchall()
        result: List[ImportBatch] = []
        for row in rows:
            result.append(
                ImportBatch(
                    id=row["id"],
                    household_id=row["household_id"],
                    source_type=SourceType(row["source_type"]),
                    original_filename=row["original_filename"],
                    status=ImportStatus(row["status"]),
                    total_items=row["total_items"],
                    processed_items=row["processed_items"],
                    error_summary=row["error_summary"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                    processing_started_at=datetime.fromisoformat(row["processing_started_at"]) if row["processing_started_at"] else None,
                    processing_completed_at=datetime.fromisoformat(row["processing_completed_at"]) if row["processing_completed_at"] else None,
                )
            )
        return result
