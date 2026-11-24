import csv
import io
from datetime import date
from typing import Optional
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.shared.enums import MovementType, ReviewStatus


class ExportMovementsCsvUseCase:
    """Exports approved financial entries of a household to standard CSV format."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        financial_entry_repo: FinancialEntryRepository,
    ) -> None:
        self.household_repo = household_repo
        self.financial_entry_repo = financial_entry_repo

    def execute(
        self,
        household_id: str,
        user_id: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        movement_type: Optional[MovementType] = None,
    ) -> str:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {household_id} not found")
        if not household.is_member(user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User {user_id} is not an authorized member of household {household_id}"
            )

        # Invariant: Only Approved movements participate in official reports / exports
        entries = self.financial_entry_repo.list_entries(
            household_id=household_id,
            status=ReviewStatus.APPROVED,
            movement_type=movement_type,
            start_date=start_date,
            end_date=end_date,
        )

        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow([
            "ID",
            "Fecha",
            "Tipo",
            "Monto",
            "Moneda",
            "Categoría",
            "Descripción",
            "Estado",
            "Aprobado Por",
            "Fecha Aprobación",
            "Fuente",
        ])

        for e in entries:
            writer.writerow([
                e.id,
                e.transaction_date.value.isoformat(),
                e.movement_type.value,
                f"{e.amount.amount:.2f}",
                e.amount.currency.code,
                e.category.name,
                e.description,
                e.review_status.value,
                e.approved_by or "",
                e.approved_at.isoformat() if e.approved_at else "",
                e.source_reference.storage_path or e.source_reference.source_item_id if e.source_reference else "",
            ])

        return output.getvalue()
