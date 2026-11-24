from backend.app.domain.shared.enums import (
    ExtractionMethod,
    HouseholdStatus,
    ImportStatus,
    MovementType,
    ProcessingStatus,
    QueryType,
    ReviewStatus,
    SourceType,
)


def test_enums_values() -> None:
    assert HouseholdStatus.ACTIVE == "active"
    assert HouseholdStatus.INACTIVE == "inactive"

    assert ImportStatus.PENDING == "pending"
    assert ImportStatus.PROCESSING == "processing"
    assert ImportStatus.COMPLETED == "completed"
    assert ImportStatus.COMPLETED_WITH_WARNINGS == "completed_with_warnings"
    assert ImportStatus.FAILED == "failed"

    assert SourceType.WHATSAPP_TEXT == "whatsapp_text"
    assert SourceType.IMAGE == "image"
    assert SourceType.DOCUMENT == "document"

    assert MovementType.INCOME == "income"
    assert MovementType.EXPENSE == "expense"

    assert ReviewStatus.PENDING == "pending"
    assert ReviewStatus.APPROVED == "approved"
    assert ReviewStatus.DISCARDED == "discarded"

    assert ExtractionMethod.RULES == "rules"
    assert ExtractionMethod.LLM == "llm"
    assert ExtractionMethod.HYBRID == "hybrid"

    assert ProcessingStatus.PROCESSED == "processed"
    assert QueryType.HYBRID == "hybrid"
