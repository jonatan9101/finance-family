from typing import List, Optional, Protocol
from backend.app.domain.household.household import Household


class HouseholdRepository(Protocol):
    """Port for Household persistence."""

    def save(self, household: Household) -> None:
        """Saves or updates a household entity."""
        ...

    def get_by_id(self, household_id: str) -> Optional[Household]:
        """Retrieves household by its unique ID."""
        ...

    def list_for_user(self, user_id: str) -> List[Household]:
        """Lists households where user is an authorized member."""
        ...
