from typing import List, Optional, Protocol
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import MessagingProvider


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

    def get_by_messaging_chat(
        self, provider: MessagingProvider, external_chat_id: str
    ) -> Optional[Household]:
        """Resolves tenant household for an active/paused external messaging group."""
        ...

    def get_by_pairing_code_hash(
        self, provider: MessagingProvider, pairing_code_hash: str
    ) -> Optional[Household]:
        """Resolves tenant household for a pending pairing code SHA-256 hash."""
        ...

    def complete_messaging_pairing_atomic(
        self,
        household: Household,
        provider: MessagingProvider,
        expected_pairing_code_hash: str,
    ) -> bool:
        """Atomically transitions pending_pairing -> active matching expected_pairing_code_hash."""
        ...
