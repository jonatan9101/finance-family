import pytest
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import ImportStatus, SourceType
from backend.app.domain.shared.exceptions import InvariantViolationException


def test_create_import_batch() -> None:
    batch = ImportBatch.create(
        household_id="hh-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="_chat.txt",
    )
    assert batch.household_id == "hh-1"
    assert batch.source_type == SourceType.WHATSAPP_TEXT
    assert batch.status == ImportStatus.PENDING
    assert batch.processing_started_at is None


def test_valid_processing_lifecycle() -> None:
    batch = ImportBatch.create(
        household_id="hh-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="_chat.txt",
    )
    batch.start_processing()
    assert batch.status == ImportStatus.PROCESSING
    assert batch.processing_started_at is not None

    batch.mark_completed(total_items=10, processed_items=10)
    assert batch.status == ImportStatus.COMPLETED
    assert batch.total_items == 10
    assert batch.processed_items == 10
    assert batch.processing_completed_at is not None


def test_completed_with_warnings() -> None:
    batch = ImportBatch.create(
        household_id="hh-1",
        source_type=SourceType.IMAGE,
        original_filename="receipt.jpg",
    )
    batch.start_processing()
    batch.mark_completed_with_warnings(
        total_items=1, processed_items=0, warnings="Low OCR confidence"
    )
    assert batch.status == ImportStatus.COMPLETED_WITH_WARNINGS
    assert batch.error_summary == "Low OCR confidence"


def test_mark_failed_and_retry() -> None:
    batch = ImportBatch.create(
        household_id="hh-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="_chat.txt",
    )
    batch.start_processing()
    batch.mark_failed("Corrupted file format")
    assert batch.status == ImportStatus.FAILED
    assert batch.error_summary == "Corrupted file format"

    batch.reset_for_retry()
    assert batch.status == ImportStatus.PENDING
    assert batch.error_summary is None


def test_invalid_transitions() -> None:
    batch = ImportBatch.create(
        household_id="hh-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="_chat.txt",
    )
    # Cannot complete from PENDING
    with pytest.raises(InvariantViolationException, match="Must be 'processing'"):
        batch.mark_completed(5, 5)

    batch.start_processing()
    batch.mark_completed(5, 5)

    # Cannot start processing again from COMPLETED
    with pytest.raises(InvariantViolationException, match="Must be 'pending'"):
        batch.start_processing()

    # Cannot reset from COMPLETED
    with pytest.raises(InvariantViolationException, match="Only failed or warning states"):
        batch.reset_for_retry()
