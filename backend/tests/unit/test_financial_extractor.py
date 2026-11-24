from datetime import datetime, timezone
from decimal import Decimal
import pytest
from backend.app.domain.shared.enums import MovementType, ReviewStatus, SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.tests.async_helper import run_sync


def make_source_item(text: str, is_system: bool = False, extracted_text: str = None) -> SourceItem:
    return SourceItem(
        id="",
        household_id="hh-1",
        import_batch_id="batch-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_text=text,
        extracted_text=extracted_text,
        sender="Juan",
        occurred_at=datetime(2026, 11, 15, 8, 30, tzinfo=timezone.utc),
        line_number=2,
        is_system_message=is_system,
    )


def test_extract_realized_expense() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("Pagué 45.000 de mercado en el Éxito.")
    candidate = run_sync(extractor.extract_candidate(item))

    assert candidate is not None
    assert candidate.household_id == "hh-1"
    assert candidate.review_status == ReviewStatus.PENDING
    assert candidate.movement_type == MovementType.EXPENSE
    assert candidate.amount.amount == Decimal("45000.00")
    assert candidate.category.name == "Alimentación"
    assert candidate.source_reference.source_item_id == item.id
    assert candidate.is_pending()


def test_extract_realized_income() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("Me consignaron 1.500.000 de salario.")
    candidate = run_sync(extractor.extract_candidate(item))

    assert candidate is not None
    assert candidate.movement_type == MovementType.INCOME
    assert candidate.amount.amount == Decimal("1500000.00")
    assert candidate.category.name == "Salario e Ingresos"
    assert candidate.review_status == ReviewStatus.PENDING


def test_reject_future_payment_mention() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("Mañana pagaré 100.000 del colegio.")
    candidate = run_sync(extractor.extract_candidate(item))

    # Invariant: Future intentions must NOT generate realized movements
    assert candidate is None


def test_reject_question_about_finances() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("¿Cuánto nos costó el almuerzo de hoy?")
    candidate = run_sync(extractor.extract_candidate(item))

    # Invariant: Questions must NOT generate movements
    assert candidate is None


def test_reject_hypothetical_financial_mention() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("Si compramos la mesa nos saldría en 300.000 pesos.")
    candidate = run_sync(extractor.extract_candidate(item))

    # Invariant: Hypothetical discussions must NOT generate movements
    assert candidate is None


def test_extract_from_ocr_text() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    ocr_text = "DROGUERÍA LA REBAJA\nMEDICAMENTOS VARIOS\nTOTAL: $ 47.000\nFECHA: 15/11/2026"
    item = make_source_item("receipt.png", extracted_text=ocr_text)
    candidate = run_sync(extractor.extract_candidate(item))

    assert candidate is not None
    assert candidate.amount.amount == Decimal("47000.00")
    assert candidate.movement_type == MovementType.EXPENSE
    assert candidate.category.name == "Salud"
    assert candidate.review_status == ReviewStatus.PENDING


def test_system_messages_ignored() -> None:
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    item = make_source_item("Los mensajes y llamadas están cifrados", is_system=True)
    candidate = run_sync(extractor.extract_candidate(item))
    assert candidate is None
