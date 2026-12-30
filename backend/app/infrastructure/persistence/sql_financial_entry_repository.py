from datetime import date
from decimal import Decimal
from typing import Any, List, Optional
from backend.app.application.ports.repositories.financial_entry_repository import (
    FinancialEntryRepository,
    FinancialSummaryDTO,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import ExtractionMethod, MovementType, ReviewStatus, SourceType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.source_reference import SourceReference
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.infrastructure.persistence.database import (
    Database,
    is_valid_uuid,
    to_datetime,
    to_decimal,
    to_str,
)


class SqlFinancialEntryRepository(FinancialEntryRepository):
    """SQL implementation of FinancialEntryRepository (PostgreSQL & SQLite).

    Guarantees:
    - All queries strictly filtered by household_id.
    - SQL is the single source of truth for financial totals.
    - Only 'approved' entries are included in official financial summaries.
    - Decimal precision preserved without float rounding errors.
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, entry: FinancialEntry) -> None:
        amount_param: Any = entry.amount.amount if self.db.is_postgres else str(entry.amount.amount)
        with self.db.connect(write=True) as conn:
            conn.execute(
                self.db.adapt_query(
                    """
                    INSERT INTO financial_entries (
                        id, household_id, account_id, source_item_id, movement_type, amount,
                        currency, transaction_date, description, category,
                        review_status, extraction_method, confidence, notes,
                        approved_by, approved_at, discarded_by, discarded_at,
                        discard_reason, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        account_id = excluded.account_id,
                        movement_type = excluded.movement_type,
                        amount = excluded.amount,
                        currency = excluded.currency,
                        transaction_date = excluded.transaction_date,
                        description = excluded.description,
                        category = excluded.category,
                        review_status = excluded.review_status,
                        notes = excluded.notes,
                        approved_by = excluded.approved_by,
                        approved_at = excluded.approved_at,
                        discarded_by = excluded.discarded_by,
                        discarded_at = excluded.discarded_at,
                        discard_reason = excluded.discard_reason,
                        updated_at = excluded.updated_at;
                    """
                ),
                (
                    entry.id,
                    entry.household_id,
                    entry.account_id,
                    entry.source_item_id,
                    entry.movement_type.value,
                    amount_param,
                    entry.amount.currency.code,
                    entry.transaction_date.to_iso(),
                    entry.description,
                    entry.category.name,
                    entry.review_status.value,
                    entry.extraction_method.value,
                    entry.confidence,
                    entry.notes,
                    entry.approved_by,
                    entry.approved_at.isoformat() if entry.approved_at else None,
                    entry.discarded_by,
                    entry.discarded_at.isoformat() if entry.discarded_at else None,
                    entry.discard_reason,
                    entry.created_at.isoformat(),
                    entry.updated_at.isoformat() if entry.updated_at else None,
                ),
            )

    def get_by_id(self, household_id: str, entry_id: str) -> Optional[FinancialEntry]:
        if self.db.is_postgres and (not is_valid_uuid(household_id) or not is_valid_uuid(entry_id)):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT fe.*,
                           si.source_type AS si_source_type,
                           si.storage_path AS si_storage_path,
                           si.sender AS si_sender,
                           si.original_text AS si_original_text,
                           si.extracted_text AS si_extracted_text
                    FROM financial_entries fe
                    LEFT JOIN source_items si ON si.id = fe.source_item_id
                    WHERE fe.id = ? AND fe.household_id = ?;
                    """
                ),
                (entry_id, household_id),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def find_by_source_item_id(
        self, household_id: str, source_item_id: str
    ) -> Optional[FinancialEntry]:
        if not source_item_id:
            return None
        if self.db.is_postgres and (
            not is_valid_uuid(household_id) or not is_valid_uuid(source_item_id)
        ):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT fe.*,
                           si.source_type AS si_source_type,
                           si.storage_path AS si_storage_path,
                           si.sender AS si_sender,
                           si.original_text AS si_original_text,
                           si.extracted_text AS si_extracted_text
                    FROM financial_entries fe
                    LEFT JOIN source_items si ON si.id = fe.source_item_id
                    WHERE fe.household_id = ? AND fe.source_item_id = ?
                    ORDER BY fe.created_at ASC
                    LIMIT 1;
                    """
                ),
                (household_id, source_item_id),
            ).fetchone()
        if not row:
            return None
        return self._map_row(row)

    def list_entries(
        self,
        household_id: str,
        status: Optional[ReviewStatus] = None,
        movement_type: Optional[MovementType] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        category_name: Optional[str] = None,
    ) -> List[FinancialEntry]:
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return []

        query = """
            SELECT fe.*,
                   si.source_type AS si_source_type,
                   si.storage_path AS si_storage_path,
                   si.sender AS si_sender,
                   si.original_text AS si_original_text,
                   si.extracted_text AS si_extracted_text
            FROM financial_entries fe
            LEFT JOIN source_items si ON si.id = fe.source_item_id
            WHERE fe.household_id = ?
        """
        params: List[Any] = [household_id]

        if status:
            query += " AND fe.review_status = ?"
            params.append(status.value)
        if movement_type:
            query += " AND fe.movement_type = ?"
            params.append(movement_type.value)
        if start_date:
            query += " AND fe.transaction_date >= ?"
            params.append(start_date.isoformat())
        if end_date:
            query += " AND fe.transaction_date <= ?"
            params.append(end_date.isoformat())
        if category_name:
            query += " AND fe.category = ?"
            params.append(category_name)

        query += " ORDER BY fe.transaction_date DESC, fe.created_at DESC;"

        with self.db.connect() as conn:
            rows = conn.execute(self.db.adapt_query(query), tuple(params)).fetchall()
        return [self._map_row(r) for r in rows]

    def get_financial_summary(
        self,
        household_id: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> FinancialSummaryDTO:
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return FinancialSummaryDTO(
                total_income=Decimal("0.00"),
                total_expense=Decimal("0.00"),
                net_balance=Decimal("0.00"),
                approved_count=0,
                pending_count=0,
                discarded_count=0,
            )

        # Invariant: SQL is the source of truth for calculations over APPROVED entries
        query_approved = """
            SELECT
                COALESCE(SUM(CASE WHEN movement_type = 'income' THEN CAST(amount AS NUMERIC) ELSE 0 END), 0) AS total_income,
                COALESCE(SUM(CASE WHEN movement_type = 'expense' THEN CAST(amount AS NUMERIC) ELSE 0 END), 0) AS total_expense,
                COUNT(*) AS count_approved
            FROM financial_entries
            WHERE household_id = ? AND review_status = 'approved'
        """
        params: List[Any] = [household_id]

        if start_date:
            query_approved += " AND transaction_date >= ?"
            params.append(start_date.isoformat())
        if end_date:
            query_approved += " AND transaction_date <= ?"
            params.append(end_date.isoformat())

        query_counts = """
            SELECT
                COALESCE(SUM(CASE WHEN review_status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_count,
                COALESCE(SUM(CASE WHEN review_status = 'discarded' THEN 1 ELSE 0 END), 0) AS discarded_count
            FROM financial_entries
            WHERE household_id = ?
        """

        with self.db.connect() as conn:
            row_app = conn.execute(self.db.adapt_query(query_approved), tuple(params)).fetchone()
            row_counts = conn.execute(self.db.adapt_query(query_counts), (household_id,)).fetchone()

        total_income = to_decimal(row_app["total_income"])
        total_expense = to_decimal(row_app["total_expense"])
        net_balance = total_income - total_expense

        return FinancialSummaryDTO(
            total_income=total_income,
            total_expense=total_expense,
            net_balance=net_balance,
            approved_count=int(row_app["count_approved"] or 0),
            pending_count=int(row_counts["pending_count"] or 0),
            discarded_count=int(row_counts["discarded_count"] or 0),
        )

    def _map_row(self, row: dict) -> FinancialEntry:
        row_keys = row.keys() if hasattr(row, "keys") else []
        source_item_id = to_str(row["source_item_id"])
        source_ref = None
        if source_item_id:
            si_storage = row["si_storage_path"] if "si_storage_path" in row_keys else None
            si_extracted = row["si_extracted_text"] if "si_extracted_text" in row_keys else None
            si_original = row["si_original_text"] if "si_original_text" in row_keys else None
            si_source_type_raw = row["si_source_type"] if "si_source_type" in row_keys else None
            si_source_type = SourceType(si_source_type_raw) if si_source_type_raw else None
            si_sender = row["si_sender"] if "si_sender" in row_keys else None
            evidence = si_extracted or si_original or row["description"]
            source_ref = SourceReference(
                source_item_id=source_item_id,
                original_text=evidence,
                storage_path=si_storage,
                source_type=si_source_type,
                sender=si_sender,
            )

        return FinancialEntry(
            id=str(row["id"]),
            household_id=str(row["household_id"]),
            account_id=to_str(row["account_id"]) if "account_id" in row_keys else None,
            movement_type=MovementType(row["movement_type"]),
            amount=Money(to_decimal(row["amount"]), row["currency"]),
            transaction_date=TransactionDate(row["transaction_date"]),
            description=row["description"],
            category=Category(row["category"]),
            review_status=ReviewStatus(row["review_status"]),
            source_item_id=source_item_id,
            source_reference=source_ref,
            extraction_method=ExtractionMethod(row["extraction_method"]),
            confidence=float(row["confidence"]),
            notes=row["notes"],
            approved_by=to_str(row["approved_by"]),
            approved_at=to_datetime(row["approved_at"]),
            discarded_by=to_str(row["discarded_by"]),
            discarded_at=to_datetime(row["discarded_at"]),
            discard_reason=row["discard_reason"],
            created_at=to_datetime(row["created_at"]),  # type: ignore[arg-type]
            updated_at=to_datetime(row["updated_at"]),
        )
