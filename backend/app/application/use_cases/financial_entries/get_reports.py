from datetime import date
from typing import Optional
from backend.app.application.ports.repositories.financial_entry_repository import (
    FinancialEntryRepository,
    FinancialSummaryDTO,
)
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
    UnauthorizedHouseholdAccessException,
)


class GetFinancialReportUseCase:
    """Use case: Computes official financial report strictly over approved entries using SQL."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        entry_repo: FinancialEntryRepository,
    ) -> None:
        self.household_repo = household_repo
        self.entry_repo = entry_repo

    def execute(
        self,
        household_id: str,
        user_id: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> FinancialSummaryDTO:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise EntityNotFoundApplicationException(f"Household '{household_id}' not found.")
        if not household.is_member(user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User '{user_id}' is not authorized to view reports of household '{household_id}'."
            )

        return self.entry_repo.get_financial_summary(
            household_id=household_id,
            start_date=start_date,
            end_date=end_date,
        )
