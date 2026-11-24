from datetime import date
import pytest
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.exceptions import (
    InvalidCategoryException,
    InvalidCurrencyException,
    InvalidSourceReferenceException,
    InvalidTransactionDateException,
)
from backend.app.domain.shared.financial_details import FinancialDetails
from backend.app.domain.shared.source_reference import SourceReference
from backend.app.domain.shared.transaction_date import TransactionDate


def test_currency_code_validation() -> None:
    c = CurrencyCode("cop")
    assert c.code == "COP"
    assert str(c) == "COP"

    with pytest.raises(InvalidCurrencyException, match="3-letter"):
        CurrencyCode("CO")

    with pytest.raises(InvalidCurrencyException, match="Unsupported currency"):
        CurrencyCode("XYZ")


def test_transaction_date_from_date_and_string() -> None:
    d1 = TransactionDate(date(2026, 11, 15))
    assert d1.to_iso() == "2026-11-15"
    assert d1.format_es() == "15/11/2026"

    d2 = TransactionDate("2026-11-15")
    assert d2 == d1

    d3 = TransactionDate("15/11/2026")
    assert d3 == d1

    with pytest.raises(InvalidTransactionDateException):
        TransactionDate("invalid-date")


def test_transaction_date_comparisons() -> None:
    d1 = TransactionDate("2026-11-01")
    d2 = TransactionDate("2026-11-15")
    assert d1 < d2
    assert d2 > d1


def test_category_validation() -> None:
    cat = Category("Alimentación")
    assert cat.name == "Alimentación"

    with pytest.raises(InvalidCategoryException):
        Category("")

    with pytest.raises(InvalidCategoryException):
        Category("A")  # too short


def test_source_reference() -> None:
    ref = SourceReference(
        source_item_id="item-123",
        original_text="Pagué 45.000 de mercado",
        line_number=5,
    )
    assert ref.source_item_id == "item-123"
    assert ref.line_number == 5

    with pytest.raises(InvalidSourceReferenceException):
        SourceReference("", "some text")


def test_financial_details() -> None:
    details = FinancialDetails(description="Pago de energía eléctrica", payer="Juan")
    assert details.description == "Pago de energía eléctrica"
    assert details.payer == "Juan"

    empty_desc = FinancialDetails(description="")
    assert empty_desc.description == "Sin descripción"
