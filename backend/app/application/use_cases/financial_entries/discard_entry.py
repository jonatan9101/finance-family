from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry


@dataclass(frozen=True)
class DiscardFinancialEntryCommand:
    household_id: str
    user_id: str
    entry_id: str
    reason: Optional[str] = None


class DiscardFinancialEntryUseCase:
    """Use case: Discards a pending financial entry, recording user, time, and reason."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        entry_repo: FinancialEntryRepository,
    ) -> None:
        self.household_repo = household_repo
        self.entry_repo = entry_repo

    def execute(self, cmd: DiscardFinancialEntryCommand) -> FinancialEntry:
        household = self.household_repo.get_by_id(cmd.household_id)
        if not household:
            raise EntityNotFoundApplicationException(f"Household '{cmd.household_id}' not found.")
        if not household.is_member(cmd.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User '{cmd.user_id}' is not authorized to discard entries in household '{cmd.household_id}'."
            )

        entry = self.entry_repo.get_by_id(cmd.household_id, cmd.entry_id)
        if not entry:
            raise EntityNotFoundApplicationException(f"Financial entry '{cmd.entry_id}' not found.")

        # Invariant: discarded entries are audited and excluded from official totals
        entry.discard(user_id=cmd.user_id, reason=cmd.reason)
        self.entry_repo.save(entry)
        return entry
