from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import HouseholdRole


@dataclass(frozen=True)
class AddHouseholdMemberCommand:
    household_id: str
    actor_user_id: str
    target_user_id: str
    role: Optional[HouseholdRole] = None


@dataclass(frozen=True)
class RemoveHouseholdMemberCommand:
    household_id: str
    actor_user_id: str
    target_user_id: str


class ManageHouseholdMembersUseCase:
    """Use case enforcing ADMIN RBAC and last-admin domain invariant on household membership changes."""

    def __init__(self, household_repo: HouseholdRepository) -> None:
        self.household_repo = household_repo

    def add_member(self, cmd: AddHouseholdMemberCommand) -> Household:
        household = self._require_admin(cmd.household_id, cmd.actor_user_id)
        household.add_member(cmd.target_user_id, role=cmd.role)
        self.household_repo.save(household)
        return household

    def remove_member(self, cmd: RemoveHouseholdMemberCommand) -> Household:
        household = self._require_admin(cmd.household_id, cmd.actor_user_id)
        household.remove_member(cmd.target_user_id)
        self.household_repo.save(household)
        return household

    def _require_admin(self, household_id: str, actor_user_id: str) -> Household:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {household_id} not found")
        if not household.is_member(actor_user_id):
            raise UnauthorizedHouseholdAccessException(
                "No perteneces a este hogar."
            )
        if not household.is_admin(actor_user_id):
            raise AdminRoleRequiredException(
                "Solo el administrador del hogar puede gestionar miembros."
            )
        return household
