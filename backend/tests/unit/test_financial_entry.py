from decimal import Decimal
import pytest
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import ExtractionMethod, MovementType, ReviewStatus
from backend.app.domain.shared.exceptions import InvariantViolationException
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate


def test_create_candidate_starts_as_pending() -> None:
    entry = FinancialEntry.create_candidate(
        household_id="hh-1",
        movement_type=MovementType.EXPENSE,
        amount=Money(45000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Compra de mercado",
        category=Category("Alimentación"),
    )
    assert entry.is_pending()
    assert not entry.is_approved()
    assert not entry.is_discarded()
    assert entry.amount.amount == Decimal("45000.00")
    assert entry.review_status == ReviewStatus.PENDING
    assert entry.approved_by is None
    assert entry.discarded_by is None


def test_financial_entry_strictly_positive_amount() -> None:
    with pytest.raises(InvariantViolationException, match="strictly positive"):
        FinancialEntry.create_candidate(
            household_id="hh-1",
            movement_type=MovementType.EXPENSE,
            amount=Money(0, "COP"),
            transaction_date=TransactionDate("2026-11-15"),
            description="Cero gasto",
        )

    with pytest.raises(InvariantViolationException, match="strictly positive"):
        FinancialEntry.create_candidate(
            household_id="hh-1",
            movement_type=MovementType.EXPENSE,
            amount=Money(-1000, "COP"),
            transaction_date=TransactionDate("2026-11-15"),
            description="Gasto negativo",
        )


def test_approve_pending_entry() -> None:
    entry = FinancialEntry.create_candidate(
        household_id="hh-1",
        movement_type=MovementType.INCOME,
        amount=Money(1500000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Pago de salario",
        category=Category("Salario e Ingresos"),
    )
    # Cannot approve without account_id
    with pytest.raises(InvariantViolationException, match="account_id requerido"):
        entry.approve(user_id="user-123")

    entry.approve(user_id="user-123", account_id="acc-main-1")
    assert entry.is_approved()
    assert entry.account_id == "acc-main-1"
    assert entry.review_status == ReviewStatus.APPROVED
    assert entry.approved_by == "user-123"
    assert entry.approved_at is not None

    # Cannot approve again
    with pytest.raises(InvariantViolationException, match="Cannot approve entry in state 'approved'"):
        entry.approve(user_id="user-123", account_id="acc-main-1")

    # Cannot discard already approved entry
    with pytest.raises(InvariantViolationException, match="Cannot discard entry in state 'approved'"):
        entry.discard(user_id="user-123")


def test_discard_pending_entry() -> None:
    entry = FinancialEntry.create_candidate(
        household_id="hh-1",
        movement_type=MovementType.EXPENSE,
        amount=Money(100000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Pago hipotético",
    )
    entry.discard(user_id="user-123", reason="Mención hipotética, no realizado")
    assert entry.is_discarded()
    assert entry.review_status == ReviewStatus.DISCARDED
    assert entry.discarded_by == "user-123"
    assert entry.discard_reason == "Mención hipotética, no realizado"
    assert entry.discarded_at is not None

    # Cannot approve already discarded entry
    with pytest.raises(InvariantViolationException, match="Cannot approve entry in state 'discarded'"):
        entry.approve(user_id="user-123")


def test_correct_pending_entry() -> None:
    entry = FinancialEntry.create_candidate(
        household_id="hh-1",
        movement_type=MovementType.EXPENSE,
        amount=Money(30000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Transporte",
    )
    entry.correct(
        amount=Money(35000, "COP"),
        description="Transporte en taxi",
        category=Category("Transporte"),
    )
    assert entry.amount.amount == Decimal("35000.00")
    assert entry.description == "Transporte en taxi"
    assert entry.category.name == "Transporte"

    # Cannot correct after approval
    entry.approve(user_id="user-1", account_id="acc-main-1")
    with pytest.raises(InvariantViolationException, match="Cannot correct entry in state 'approved'"):
        entry.correct(description="Nuevo transporte")
