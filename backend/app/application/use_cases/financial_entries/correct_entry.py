from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import MovementType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate


@dataclass(frozen=True)
class CorrectFinancialEntryCommand:
    household_id: str
    user_id: str
    entry_id: str
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    movement_type: Optional[str] = None
    transaction_date: Optional[str] = None
    description: Optional[str] = None
    category_name: Optional[str] = None
    account_id: Optional[str] = None
    notes: Optional[str] = None


class CorrectFinancialEntryUseCase:
    """Use case allowing authorized users to correct details of a pending candidate."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        entry_repo: FinancialEntryRepository,
    ) -> None:
        self.household_repo = household_repo
        self.entry_repo = entry_repo

    def execute(self, cmd: CorrectFinancialEntryCommand) -> FinancialEntry:
        household = self.household_repo.get_by_id(cmd.household_id)
        if not household:
            raise EntityNotFoundApplicationException(f"Household '{cmd.household_id}' not found.")
        if not household.is_member(cmd.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User '{cmd.user_id}' is not authorized in household '{cmd.household_id}'."
            )

        entry = self.entry_repo.get_by_id(cmd.household_id, cmd.entry_id)
        if not entry:
            raise EntityNotFoundApplicationException(f"Financial entry '{cmd.entry_id}' not found.")

        money = None
        if cmd.amount is not None:
            curr = cmd.currency or entry.amount.currency.code
            money = Money(cmd.amount, curr)

        m_type = MovementType(cmd.movement_type) if cmd.movement_type else None
        t_date = TransactionDate(cmd.transaction_date) if cmd.transaction_date else None
        category = Category(cmd.category_name) if cmd.category_name else None

        validated_account_id = None
        if cmd.account_id is not None:
            validated_account_id = household.require_active_account(cmd.account_id).id

        entry.correct(
            amount=money,
            movement_type=m_type,
            transaction_date=t_date,
            description=cmd.description,
            category=category,
            account_id=validated_account_id,
            notes=cmd.notes,
        )

        self.entry_repo.save(entry)
        return entry
