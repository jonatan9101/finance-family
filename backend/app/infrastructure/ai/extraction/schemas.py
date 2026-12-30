from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from backend.app.domain.shared.currency import CurrencyCode


_CURRENCY_ALIASES = {
    "$": "COP",
    "COL": "COP",
    "PESO": "COP",
    "PESOS": "COP",
    "COP$": "COP",
    "US$": "USD",
    "U$D": "USD",
}


class RawExtractionSchema(BaseModel):
    """Pydantic schema defining the structured JSON contract for LLM extraction."""

    has_movement: bool = Field(description="True if an actual financial movement was realized/completed.")
    movement_type: Optional[Literal["income", "expense"]] = Field(
        default=None, description="income or expense if realized."
    )
    amount: Optional[Decimal] = Field(default=None, description="Positive transaction amount.")
    currency: str = Field(default="COP", description="ISO 4217 Currency Code, e.g. COP.")
    transaction_date: Optional[str] = Field(default=None, description="YYYY-MM-DD date if identifiable.")
    description: Optional[str] = Field(default=None, description="Concise concept description.")
    category_suggestion: Optional[str] = Field(default=None, description="Suggested household category.")
    evidence_text: str = Field(default="", description="Verbatim textual evidence backing this entry.")
    event_status: Literal["completed", "future_intention", "question", "hypothetical", "insufficient_evidence"] = Field(
        description="Economic event classification."
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Extraction confidence score.")
    needs_review: bool = Field(default=True, description="Always requires human review.")

    @field_validator("currency", mode="before")
    @classmethod
    def validate_and_normalize_currency(cls, value: Any) -> str:
        if value is None:
            return "COP"
        if not isinstance(value, str):
            raise ValueError("Currency code must be a string.")
        cleaned = value.strip().upper()
        if not cleaned:
            return "COP"
        cleaned = _CURRENCY_ALIASES.get(cleaned, cleaned)
        if not re.fullmatch(r"[A-Z]{3}", cleaned):
            raise ValueError("Currency code must be a 3-letter ISO 4217 code.")
        if cleaned not in CurrencyCode.SUPPORTED_CURRENCIES:
            raise ValueError(f"Unsupported ISO currency code: '{cleaned}'.")
        return cleaned

    @field_validator("transaction_date", mode="before")
    @classmethod
    def sanitize_transaction_date(cls, value: Any) -> Optional[str]:
        """Accepts valid ISO YYYY-MM-DD (or DD/MM/YYYY); degrades relative/invalid dates to None for safe fallback."""
        if value is None or not isinstance(value, str):
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        parsed: Optional[date] = None
        try:
            parsed = date.fromisoformat(cleaned)
        except ValueError:
            try:
                parsed = datetime.strptime(cleaned, "%d/%m/%Y").date()
            except ValueError:
                return None
        if parsed.year < 2000 or parsed.year > 2100:
            return None
        return parsed.isoformat()

    @field_validator("category_suggestion", mode="before")
    @classmethod
    def sanitize_category_suggestion(cls, value: Any) -> Optional[str]:
        """Normalizes category suggestion length (2..100); degrades short/blank strings to None for safe fallback."""
        if value is None or not isinstance(value, str):
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            return None
        return cleaned[:100]
