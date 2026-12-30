from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import uuid
from backend.app.domain.shared.enums import ImportStatus, SourceType
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass
class ImportBatch:
    """ImportBatch Aggregate Root.
    
    Represents an imported batch of sources (WhatsApp TXT or Receipts).
    Controls processing state, error accounting, and lifecycle transitions.
    """

    id: str
    household_id: str
    source_type: SourceType
    original_filename: str
    status: ImportStatus = ImportStatus.PENDING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    processing_started_at: Optional[datetime] = None
    processing_completed_at: Optional[datetime] = None
    total_items: int = 0
    processed_items: int = 0
    error_summary: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("household_id must be a non-empty string.")
        if not self.original_filename or not isinstance(self.original_filename, str):
            raise InvariantViolationException("original_filename must be a non-empty string.")

    @classmethod
    def create(cls, household_id: str, source_type: SourceType, original_filename: str) -> "ImportBatch":
        return cls(
            id=str(uuid.uuid4()),
            household_id=household_id,
            source_type=source_type,
            original_filename=original_filename,
            status=ImportStatus.PENDING,
            created_at=datetime.now(timezone.utc),
        )

    def start_processing(self) -> None:
        if self.status != ImportStatus.PENDING:
            raise InvariantViolationException(
                f"Cannot start processing batch in state '{self.status.value}'. Must be 'pending'."
            )
        self.status = ImportStatus.PROCESSING
        self.processing_started_at = datetime.now(timezone.utc)
        self.error_summary = None

    def mark_completed(self, total_items: int, processed_items: int) -> None:
        if self.status != ImportStatus.PROCESSING:
            raise InvariantViolationException(
                f"Cannot mark batch completed from state '{self.status.value}'. Must be 'processing'."
            )
        if total_items < 0 or processed_items < 0:
            raise InvariantViolationException("Item counts cannot be negative.")
        if processed_items < total_items:
            raise InvariantViolationException(
                f"Processed items ({processed_items}) is less than total items ({total_items}). Use mark_completed_with_warnings or mark_failed."
            )
        self.status = ImportStatus.COMPLETED
        self.total_items = total_items
        self.processed_items = processed_items
        self.processing_completed_at = datetime.now(timezone.utc)

    def mark_completed_with_warnings(self, total_items: int, processed_items: int, warnings: str) -> None:
        if self.status != ImportStatus.PROCESSING:
            raise InvariantViolationException(
                f"Cannot complete with warnings from state '{self.status.value}'. Must be 'processing'."
            )
        if total_items < 0 or processed_items < 0:
            raise InvariantViolationException("Item counts cannot be negative.")
        self.status = ImportStatus.COMPLETED_WITH_WARNINGS
        self.total_items = total_items
        self.processed_items = processed_items
        self.error_summary = warnings
        self.processing_completed_at = datetime.now(timezone.utc)

    def mark_failed(self, error_message: str) -> None:
        if self.status not in (ImportStatus.PENDING, ImportStatus.PROCESSING):
            raise InvariantViolationException(
                f"Cannot mark batch as failed from finished state '{self.status.value}'."
            )
        self.status = ImportStatus.FAILED
        self.error_summary = error_message
        self.processing_completed_at = datetime.now(timezone.utc)

    def reset_for_retry(self) -> None:
        if self.status not in (ImportStatus.FAILED, ImportStatus.COMPLETED_WITH_WARNINGS):
            raise InvariantViolationException(
                f"Cannot reset batch in state '{self.status.value}'. Only failed or warning states can be retried."
            )
        self.status = ImportStatus.PENDING
        self.processing_started_at = None
        self.processing_completed_at = None
        self.error_summary = None

    def record_streamed_item(
        self,
        succeeded: bool = True,
        warning: Optional[str] = None,
        occurred_at: Optional[datetime] = None,
    ) -> None:
        """Records an incremental item into a daily container batch for continuous channel ingestion.

        Allowed from PENDING, PROCESSING, COMPLETED, or COMPLETED_WITH_WARNINGS.
        Rejected from FAILED to preserve auditability of failed batches.
        """
        if self.status == ImportStatus.FAILED:
            raise InvariantViolationException(
                "Cannot record streamed item into a failed import batch."
            )
        now = occurred_at or datetime.now(timezone.utc)
        if self.status == ImportStatus.PENDING:
            self.processing_started_at = now

        had_prior_warnings = (
            self.status == ImportStatus.COMPLETED_WITH_WARNINGS or bool(self.error_summary)
        )
        self.total_items += 1
        if succeeded:
            self.processed_items += 1
        self.processing_completed_at = now

        cleaned_warning = (warning or "").strip()
        if cleaned_warning:
            if self.error_summary:
                combined = f"{self.error_summary}; {cleaned_warning}"
                self.error_summary = combined[:1000]
            else:
                self.error_summary = cleaned_warning[:1000]

        if (not succeeded) or bool(cleaned_warning) or had_prior_warnings:
            self.status = ImportStatus.COMPLETED_WITH_WARNINGS
        else:
            self.status = ImportStatus.COMPLETED
