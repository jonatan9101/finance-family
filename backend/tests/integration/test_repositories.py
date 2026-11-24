from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import MovementType, ReviewStatus, SourceType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository


@pytest.fixture
def test_db():
    db = Database(db_path=":memory:")
    db.create_tables()
    return db


def test_household_repository_save_and_retrieve(test_db: Database) -> None:
    repo = SqlHouseholdRepository(test_db)
    h = Household.create(name="Familia Martínez", creator_user_id="user-123")
    h.add_member("user-456")
    repo.save(h)

    retrieved = repo.get_by_id(h.id)
    assert retrieved is not None
    assert retrieved.name == "Familia Martínez"
    assert retrieved.is_member("user-123")
    assert retrieved.is_member("user-456")

    user_households = repo.list_for_user("user-456")
    assert len(user_households) == 1
    assert user_households[0].id == h.id


def test_import_batch_repository(test_db: Database) -> None:
    hh_repo = SqlHouseholdRepository(test_db)
    batch_repo = SqlImportBatchRepository(test_db)

    h = Household.create(name="Hogar Test", creator_user_id="user-1")
    hh_repo.save(h)

    batch = ImportBatch.create(
        household_id=h.id,
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="_chat.txt",
    )
    batch_repo.save(batch)

    retrieved = batch_repo.get_by_id(h.id, batch.id)
    assert retrieved is not None
    assert retrieved.original_filename == "_chat.txt"

    # Test update status
    batch.start_processing()
    batch.mark_completed(total_items=5, processed_items=5)
    batch_repo.save(batch)

    updated = batch_repo.get_by_id(h.id, batch.id)
    assert updated.total_items == 5
    assert updated.processed_items == 5


def test_source_item_repository(test_db: Database) -> None:
    hh_repo = SqlHouseholdRepository(test_db)
    batch_repo = SqlImportBatchRepository(test_db)
    item_repo = SqlSourceItemRepository(test_db)

    h = Household.create(name="Hogar Test", creator_user_id="user-1")
    hh_repo.save(h)

    batch = ImportBatch.create(household_id=h.id, source_type=SourceType.WHATSAPP_TEXT, original_filename="chat.txt")
    batch_repo.save(batch)

    item1 = SourceItem(
        id="",
        household_id=h.id,
        import_batch_id=batch.id,
        source_type=SourceType.WHATSAPP_TEXT,
        original_text="Mensaje 1",
        sender="Juan",
    )
    item2 = SourceItem(
        id="",
        household_id=h.id,
        import_batch_id=batch.id,
        source_type=SourceType.WHATSAPP_TEXT,
        original_text="Mensaje 2",
        sender="María",
    )
    item_repo.save_all([item1, item2])

    items = item_repo.list_by_batch(h.id, batch.id)
    assert len(items) == 2


def test_financial_entry_persistence_and_summary(test_db: Database) -> None:
    hh_repo = SqlHouseholdRepository(test_db)
    entry_repo = SqlFinancialEntryRepository(test_db)

    h = Household.create(name="Hogar Finanzas", creator_user_id="user-1")
    hh_repo.save(h)
    default_acc = h.get_default_account()

    # 1. Add Approved Income (1.500.000)
    income_entry = FinancialEntry.create_candidate(
        household_id=h.id,
        movement_type=MovementType.INCOME,
        amount=Money(1500000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Salario",
        category=Category("Salario e Ingresos"),
    )
    income_entry.approve("user-1", account_id=default_acc.id)
    entry_repo.save(income_entry)

    # 2. Add Approved Expense (45.000)
    expense_entry1 = FinancialEntry.create_candidate(
        household_id=h.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(45000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Mercado Éxito",
        category=Category("Alimentación"),
    )
    expense_entry1.approve("user-1", account_id=default_acc.id)
    entry_repo.save(expense_entry1)

    # 3. Add Pending Expense (20.000) - must NOT be included in official balance
    pending_expense = FinancialEntry.create_candidate(
        household_id=h.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(20000, "COP"),
        transaction_date=TransactionDate("2026-11-16"),
        description="Gasto no revisado",
    )
    entry_repo.save(pending_expense)

    # 4. Add Discarded Expense (10.000) - must NOT be included in official balance
    discarded_expense = FinancialEntry.create_candidate(
        household_id=h.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(10000, "COP"),
        transaction_date=TransactionDate("2026-11-16"),
        description="Gasto duplicado",
    )
    discarded_expense.discard(user_id="user-1", reason="Duplicado")
    entry_repo.save(discarded_expense)

    # Query summary
    summary = entry_repo.get_financial_summary(h.id)
    assert summary.total_income == Decimal("1500000.00")
    assert summary.total_expense == Decimal("45000.00")
    assert summary.net_balance == Decimal("1455000.00")
    assert summary.approved_count == 2
    assert summary.pending_count == 1
    assert summary.discarded_count == 1


def test_multi_tenant_isolation(test_db: Database) -> None:
    hh_repo = SqlHouseholdRepository(test_db)
    entry_repo = SqlFinancialEntryRepository(test_db)

    h1 = Household.create(name="Hogar 1", creator_user_id="user-1")
    h2 = Household.create(name="Hogar 2", creator_user_id="user-2")
    hh_repo.save(h1)
    hh_repo.save(h2)

    entry1 = FinancialEntry.create_candidate(
        household_id=h1.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(50000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Gasto privado Hogar 1",
    )
    entry_repo.save(entry1)

    # Trying to get entry1 using Hogar 2's id MUST return None
    cross_tenant_entry = entry_repo.get_by_id(household_id=h2.id, entry_id=entry1.id)
    assert cross_tenant_entry is None

    # Listing entries for Hogar 2 must return empty
    h2_entries = entry_repo.list_entries(household_id=h2.id)
    assert len(h2_entries) == 0

    # Summary for Hogar 2 must be 0
    h2_summary = entry_repo.get_financial_summary(household_id=h2.id)
    assert h2_summary.total_expense == Decimal("0.00")
    assert h2_summary.approved_count == 0
