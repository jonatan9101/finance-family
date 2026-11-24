from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class FinancialDetails:
    """Contextual description and auxiliary data of a financial entry."""

    description: str
    recipient_or_vendor: Optional[str] = None
    payer: Optional[str] = None
    notes: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        cleaned_desc = self.description.strip() if self.description else "Sin descripción"
        object.__setattr__(self, "description", cleaned_desc)

    def __str__(self) -> str:
        return self.description
