from dataclasses import dataclass
from typing import ClassVar, Set
from backend.app.domain.shared.exceptions import InvalidCurrencyException


@dataclass(frozen=True)
class CurrencyCode:
    """ISO 4217 Currency Code Value Object."""

    code: str

    SUPPORTED_CURRENCIES: ClassVar[Set[str]] = {
        "COP", "USD", "EUR", "MXN", "BRL", "CLP", "ARS", "PEN"
    }

    def __post_init__(self) -> None:
        if not self.code or not isinstance(self.code, str):
            raise InvalidCurrencyException("Currency code must be a non-empty string.")
        normalized = self.code.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise InvalidCurrencyException(f"Currency code must be a 3-letter ISO code: '{self.code}'")
        if normalized not in self.SUPPORTED_CURRENCIES:
            raise InvalidCurrencyException(
                f"Unsupported currency: '{normalized}'. Supported: {sorted(self.SUPPORTED_CURRENCIES)}"
            )
        object.__setattr__(self, "code", normalized)

    def __str__(self) -> str:
        return self.code

    @classmethod
    def cop(cls) -> "CurrencyCode":
        return cls("COP")

    @classmethod
    def usd(cls) -> "CurrencyCode":
        return cls("USD")

    @classmethod
    def eur(cls) -> "CurrencyCode":
        return cls("EUR")
