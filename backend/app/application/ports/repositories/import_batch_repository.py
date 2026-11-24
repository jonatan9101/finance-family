from typing import List, Optional, Protocol
from backend.app.domain.import_batch.import_batch import ImportBatch


class ImportBatchRepository(Protocol):
    """Port for ImportBatch persistence."""

    def save(self, batch: ImportBatch) -> None:
        """Saves or updates an import batch."""
        ...

    def get_by_id(self, household_id: str, batch_id: str) -> Optional[ImportBatch]:
        """Retrieves import batch enforcing household boundary."""
        ...

    def list_by_household(self, household_id: str) -> List[ImportBatch]:
        """Lists all batches for a given household."""
        ...
