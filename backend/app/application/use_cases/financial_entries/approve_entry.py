from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass(frozen=True)
class ApproveFinancialEntryCommand:
    household_id: str
    user_id: str
    entry_id: str
    account_id: Optional[str] = None


class ApproveFinancialEntryUseCase:
    """Use case: Authorizes and transitions a pending candidate to APPROVED status.

    Eric Evans DDD Invariant:
    - Settlement account is validated exclusively through the Household Aggregate Root.
    - Every approved income or expense MUST be settled to an active account of the household.
    """

    def __init__(
        self,
        household_repo: HouseholdRepository,
        entry_repo: FinancialEntryRepository,
    ) -> None:
        self.household_repo = household_repo
        self.entry_repo = entry_repo

    def execute(self, cmd: ApproveFinancialEntryCommand) -> FinancialEntry:
        household = self.household_repo.get_by_id(cmd.household_id)
        if not household:
            raise EntityNotFoundApplicationException(f"Household '{cmd.household_id}' not found.")
        if not household.is_member(cmd.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User '{cmd.user_id}' is not authorized to approve entries in household '{cmd.household_id}'."
            )

        entry = self.entry_repo.get_by_id(cmd.household_id, cmd.entry_id)
        if not entry:
            raise EntityNotFoundApplicationException(f"Financial entry '{cmd.entry_id}' not found.")

        # Validate account strictly through the Household Aggregate Root
        requested_account_id = cmd.account_id or entry.account_id
        if requested_account_id:
            account = household.require_active_account(requested_account_id)
        else:
            account = household.get_default_account()
            if not account:
                raise InvariantViolationException(
                    "El hogar no tiene una cuenta activa disponible para asentar el movimiento."
                )

        # Invariant: only pending entries can be approved and must be settled to an active household account
        entry.approve(user_id=cmd.user_id, account_id=account.id)
        self.entry_repo.save(entry)
        return entry
