from dataclasses import dataclass
from datetime import date, datetime
from typing import Union
from backend.app.domain.shared.exceptions import InvalidTransactionDateException


@dataclass(frozen=True)
class TransactionDate:
    """Transaction Date Value Object.
    
    Represents the normalized calendar date when an economic movement took place.
    Must be differentiated from import batch date or message timestamp.
    """

    value: date

    def __init__(self, value: Union[date, datetime, str]) -> None:
        if isinstance(value, datetime):
            parsed_date = value.date()
        elif isinstance(value, date):
            parsed_date = value
        elif isinstance(value, str):
            try:
                # ISO format 'YYYY-MM-DD'
                parsed_date = date.fromisoformat(value.strip())
            except ValueError:
                # Common formats like 'DD/MM/YYYY'
                try:
                    parsed_date = datetime.strptime(value.strip(), "%d/%m/%Y").date()
                except ValueError as exc:
                    raise InvalidTransactionDateException(
                        f"Cannot parse date string: '{value}'. Expected YYYY-MM-DD or DD/MM/YYYY"
                    ) from exc
        else:
            raise InvalidTransactionDateException(f"Invalid transaction date type: {type(value).__name__}")

        if parsed_date.year < 2000 or parsed_date.year > 2100:
            raise InvalidTransactionDateException(f"Transaction date year out of reasonable range: {parsed_date.year}")

        object.__setattr__(self, "value", parsed_date)

    def to_iso(self) -> str:
        return self.value.isoformat()

    def format_es(self) -> str:
        return self.value.strftime("%d/%m/%Y")

    def __str__(self) -> str:
        return self.to_iso()

    def __lt__(self, other: "TransactionDate") -> bool:
        if not isinstance(other, TransactionDate):
            return NotImplemented
        return self.value < other.value

    def __le__(self, other: "TransactionDate") -> bool:
        if not isinstance(other, TransactionDate):
            return NotImplemented
        return self.value <= other.value

    def __gt__(self, other: "TransactionDate") -> bool:
        if not isinstance(other, TransactionDate):
            return NotImplemented
        return self.value > other.value

    def __ge__(self, other: "TransactionDate") -> bool:
        if not isinstance(other, TransactionDate):
            return NotImplemented
        return self.value >= other.value

    @classmethod
    def today(cls) -> "TransactionDate":
        return cls(date.today())
