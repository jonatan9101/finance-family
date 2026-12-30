from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import List, Optional, Protocol
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.enums import MovementType, ReviewStatus


@dataclass(frozen=True)
class FinancialSummaryDTO:
    total_income: Decimal
    total_expense: Decimal
    net_balance: Decimal
    approved_count: int
    pending_count: int
    discarded_count: int


class FinancialEntryRepository(Protocol):
    """Port for FinancialEntry persistence and SQL financial aggregations."""

    def save(self, entry: FinancialEntry) -> None:
        """Saves or updates a financial entry."""
        ...

    def get_by_id(self, household_id: str, entry_id: str) -> Optional[FinancialEntry]:
        """Retrieves a financial entry enforcing household isolation."""
        ...

    def find_by_source_item_id(
        self, household_id: str, source_item_id: str
    ) -> Optional[FinancialEntry]:
        """Finds an existing financial entry linked to source_item_id within the household."""
        ...

    def list_entries(
        self,
        household_id: str,
        status: Optional[ReviewStatus] = None,
        movement_type: Optional[MovementType] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        category_name: Optional[str] = None,
    ) -> List[FinancialEntry]:
        """Lists financial entries matching filters, isolated by household."""
        ...

    def get_financial_summary(
        self,
        household_id: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> FinancialSummaryDTO:
        """Calculates official financial balance using SQL only over Approved entries."""
        ...
