from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.household.account import Account
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import AccountType


@dataclass(frozen=True)
class CreateHouseholdAccountCommand:
    household_id: str
    actor_user_id: str
    name: str
    account_type: AccountType = AccountType.SAVINGS
    currency: Optional[str] = None
    institution: Optional[str] = None
    last4: Optional[str] = None


@dataclass(frozen=True)
class DeactivateHouseholdAccountCommand:
    household_id: str
    actor_user_id: str
    account_id: str


class ManageHouseholdAccountsUseCase:
    """Use case enforcing ADMIN RBAC and Household Aggregate Root encapsulation on account mutations."""

    def __init__(self, household_repo: HouseholdRepository) -> None:
        self.household_repo = household_repo

    def create_account(self, cmd: CreateHouseholdAccountCommand) -> Account:
        household = self._require_admin(cmd.household_id, cmd.actor_user_id)
        account = household.add_account(
            name=cmd.name,
            account_type=cmd.account_type,
            currency=cmd.currency,
            institution=cmd.institution,
            last4=cmd.last4,
        )
        self.household_repo.save(household)
        return account

    def deactivate_account(self, cmd: DeactivateHouseholdAccountCommand) -> Account:
        household = self._require_admin(cmd.household_id, cmd.actor_user_id)
        account = household.deactivate_account(cmd.account_id)
        self.household_repo.save(household)
        return account

    def _require_admin(self, household_id: str, actor_user_id: str) -> Household:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {household_id} not found")
        if not household.is_member(actor_user_id):
            raise UnauthorizedHouseholdAccessException(
                "No tienes permiso para acceder a este hogar."
            )
        if not household.is_admin(actor_user_id):
            raise AdminRoleRequiredException(
                "Solo el administrador del hogar puede crear o desactivar cuentas."
            )
        return household
