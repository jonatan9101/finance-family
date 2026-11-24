from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field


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
