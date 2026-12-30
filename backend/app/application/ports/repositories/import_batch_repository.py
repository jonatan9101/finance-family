from typing import List, Optional, Protocol
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType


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

    def get_by_filename(
        self, household_id: str, source_type: SourceType, original_filename: str
    ) -> Optional[ImportBatch]:
        """Finds an import batch by household, source_type and original_filename (e.g. daily container batch)."""
        ...
