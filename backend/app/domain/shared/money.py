from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Union
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.exceptions import InvalidMoneyException


@dataclass(frozen=True)
class Money:
    """Money Value Object.
    
    Invariants:
    - Amount is always represented using Decimal, never float.
    - Two decimal places precision for currency representation.
    - Currency must be an instance of CurrencyCode.
    - Strict currency matching for addition and subtraction.
    """

    amount: Decimal
    currency: CurrencyCode

    def __init__(self, amount: Union[Decimal, int, str], currency: Union[CurrencyCode, str] = "COP") -> None:
        if isinstance(amount, float):
            raise InvalidMoneyException(
                f"Float is strictly forbidden for Money to prevent precision loss. Received float: {amount}"
            )
        try:
            decimal_amount = Decimal(str(amount)) if not isinstance(amount, Decimal) else amount
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise InvalidMoneyException(f"Invalid decimal amount: '{amount}'") from exc

        # Quantize to 2 decimal places for consistent internal arithmetic
        quantized = decimal_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        if isinstance(currency, str):
            currency_code = CurrencyCode(currency)
        elif isinstance(currency, CurrencyCode):
            currency_code = currency
        else:
            raise InvalidMoneyException(f"Invalid currency parameter: {currency}")

        object.__setattr__(self, "amount", quantized)
        object.__setattr__(self, "currency", currency_code)

    def is_positive(self) -> bool:
        return self.amount > Decimal("0.00")

    def is_zero(self) -> bool:
        return self.amount == Decimal("0.00")

    def is_negative(self) -> bool:
        return self.amount < Decimal("0.00")

    def require_positive(self) -> "Money":
        if not self.is_positive():
            raise InvalidMoneyException(f"Financial movement amount must be greater than zero. Received: {self.amount}")
        return self

    def __add__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            raise TypeError(f"Cannot add Money and {type(other).__name__}")
        if self.currency != other.currency:
            raise InvalidMoneyException(
                f"Cannot operate between different currencies: {self.currency} and {other.currency}"
            )
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            raise TypeError(f"Cannot subtract Money and {type(other).__name__}")
        if self.currency != other.currency:
            raise InvalidMoneyException(
                f"Cannot operate between different currencies: {self.currency} and {other.currency}"
            )
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, scalar: Union[int, Decimal]) -> "Money":
        if isinstance(scalar, float):
            raise InvalidMoneyException("Cannot multiply Money by float. Use int or Decimal.")
        if not isinstance(scalar, (int, Decimal)):
            raise TypeError(f"Cannot multiply Money by {type(scalar).__name__}")
        return Money(self.amount * Decimal(str(scalar)), self.currency)

    def __lt__(self, other: "Money") -> bool:
        self._ensure_same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: "Money") -> bool:
        self._ensure_same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: "Money") -> bool:
        self._ensure_same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: "Money") -> bool:
        self._ensure_same_currency(other)
        return self.amount >= other.amount

    def _ensure_same_currency(self, other: "Money") -> None:
        if not isinstance(other, Money):
            raise TypeError(f"Cannot compare Money with {type(other).__name__}")
        if self.currency != other.currency:
            raise InvalidMoneyException(
                f"Cannot compare different currencies: {self.currency} vs {other.currency}"
            )

    def format_cop(self) -> str:
        """Formatted representation for Colombian Peso ($ 125.000)."""
        int_part = int(self.amount)
        formatted_number = f"{int_part:,}".replace(",", ".")
        return f"$ {formatted_number}"

    def __str__(self) -> str:
        return f"{self.amount:.2f} {self.currency.code}"

    @classmethod
    def zero(cls, currency: Union[CurrencyCode, str] = "COP") -> "Money":
        return cls(Decimal("0.00"), currency)
