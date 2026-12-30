from typing import Optional, Protocol
from backend.app.domain.shared.enums import MessagingProvider


class MessagingSyncCursorRepository(Protocol):
    """Technical port for persisting monotonic polling cursors per messaging provider."""

    def get_last_update_id(self, provider: MessagingProvider) -> Optional[int]:
        """Returns the last processed update_id, or None if never initialized."""
        ...

    def save_last_update_id(self, provider: MessagingProvider, last_update_id: int) -> None:
        """Persists last_update_id monotonically (never regresses to a smaller value)."""
        ...
