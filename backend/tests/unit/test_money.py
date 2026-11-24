from decimal import Decimal
import pytest
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.exceptions import InvalidCurrencyException, InvalidMoneyException
from backend.app.domain.shared.money import Money


def test_money_initialization_with_decimal() -> None:
    m = Money(Decimal("150000.50"), "COP")
    assert m.amount == Decimal("150000.50")
    assert m.currency.code == "COP"


def test_money_initialization_with_int_and_string() -> None:
    m1 = Money(45000, CurrencyCode.cop())
    assert m1.amount == Decimal("45000.00")

    m2 = Money("12500.75", "USD")
    assert m2.amount == Decimal("12500.75")
    assert m2.currency.code == "USD"


def test_money_forbids_float() -> None:
    with pytest.raises(InvalidMoneyException, match="Float is strictly forbidden"):
        Money(45000.50, "COP")  # type: ignore


def test_money_addition_and_subtraction() -> None:
    m1 = Money("50000.00", "COP")
    m2 = Money("25000.50", "COP")

    total = m1 + m2
    assert total.amount == Decimal("75000.50")
    assert total.currency.code == "COP"

    diff = m1 - m2
    assert diff.amount == Decimal("24999.50")


def test_money_currency_mismatch_fails() -> None:
    cop = Money(1000, "COP")
    usd = Money(10, "USD")

    with pytest.raises(InvalidMoneyException, match="Cannot operate between different currencies"):
        _ = cop + usd

    with pytest.raises(InvalidMoneyException, match="Cannot operate between different currencies"):
        _ = cop - usd

    with pytest.raises(InvalidMoneyException, match="Cannot compare different currencies"):
        _ = cop > usd


def test_money_scaling_by_scalar() -> None:
    m = Money("10000.00", "COP")
    scaled = m * 3
    assert scaled.amount == Decimal("30000.00")

    with pytest.raises(InvalidMoneyException, match="Cannot multiply Money by float"):
        _ = m * 2.5  # type: ignore


def test_money_comparisons() -> None:
    m1 = Money(10000, "COP")
    m2 = Money(20000, "COP")
    m3 = Money(10000, "COP")

    assert m1 < m2
    assert m1 <= m3
    assert m2 > m1
    assert m1 == m3


def test_money_positive_zero_negative_invariants() -> None:
    positive = Money("100.00", "COP")
    zero = Money("0.00", "COP")
    negative = Money("-50.00", "COP")

    assert positive.is_positive()
    assert not positive.is_zero()
    assert positive.require_positive() == positive

    assert zero.is_zero()
    assert not zero.is_positive()
    with pytest.raises(InvalidMoneyException, match="must be greater than zero"):
        zero.require_positive()

    assert negative.is_negative()
    with pytest.raises(InvalidMoneyException, match="must be greater than zero"):
        negative.require_positive()


def test_money_formatting() -> None:
    m = Money("125000.00", "COP")
    assert m.format_cop() == "$ 125.000"
    assert str(m) == "125000.00 COP"
