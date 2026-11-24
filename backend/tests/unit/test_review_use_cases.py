from decimal import Decimal
import pytest
from backend.app.application.use_cases.exceptions import UnauthorizedHouseholdAccessException
from backend.app.application.use_cases.financial_entries.approve_entry import (
    ApproveFinancialEntryCommand,
    ApproveFinancialEntryUseCase,
)
from backend.app.application.use_cases.financial_entries.correct_entry import (
    CorrectFinancialEntryCommand,
    CorrectFinancialEntryUseCase,
)
from backend.app.application.use_cases.financial_entries.discard_entry import (
    DiscardFinancialEntryCommand,
    DiscardFinancialEntryUseCase,
)
from backend.app.application.use_cases.financial_entries.get_reports import GetFinancialReportUseCase
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import MovementType, ReviewStatus
from backend.app.domain.shared.exceptions import InvariantViolationException
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository


@pytest.fixture
def test_setup():
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)

    household = Household.create(name="Familia Test", creator_user_id="user-owner")
    household.add_member("user-member")
    hh_repo.save(household)

    candidate = FinancialEntry.create_candidate(
        household_id=household.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(45000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Mercado",
        category=Category("Alimentación"),
    )
    entry_repo.save(candidate)

    return {
        "hh_repo": hh_repo,
        "entry_repo": entry_repo,
        "household": household,
        "candidate": candidate,
    }


def test_approve_entry_by_authorized_user(test_setup: dict) -> None:
    hh = test_setup["household"]
    cand = test_setup["candidate"]
    use_case = ApproveFinancialEntryUseCase(test_setup["hh_repo"], test_setup["entry_repo"])

    cmd = ApproveFinancialEntryCommand(household_id=hh.id, user_id="user-member", entry_id=cand.id)
    approved = use_case.execute(cmd)

    assert approved.is_approved()
    assert approved.approved_by == "user-member"
    assert approved.review_status == ReviewStatus.APPROVED


def test_approve_entry_rejected_for_unauthorized_user(test_setup: dict) -> None:
    hh = test_setup["household"]
    cand = test_setup["candidate"]
    use_case = ApproveFinancialEntryUseCase(test_setup["hh_repo"], test_setup["entry_repo"])

    cmd = ApproveFinancialEntryCommand(household_id=hh.id, user_id="unauthorized-intruder", entry_id=cand.id)
    with pytest.raises(UnauthorizedHouseholdAccessException):
        use_case.execute(cmd)


def test_correct_entry_by_authorized_user(test_setup: dict) -> None:
    hh = test_setup["household"]
    cand = test_setup["candidate"]
    use_case = CorrectFinancialEntryUseCase(test_setup["hh_repo"], test_setup["entry_repo"])

    cmd = CorrectFinancialEntryCommand(
        household_id=hh.id,
        user_id="user-owner",
        entry_id=cand.id,
        amount=Decimal("50000.00"),
        description="Mercado en Carulla",
    )
    corrected = use_case.execute(cmd)

    assert corrected.amount.amount == Decimal("50000.00")
    assert corrected.description == "Mercado en Carulla"
    assert corrected.is_pending()


def test_discard_entry_with_traceability(test_setup: dict) -> None:
    hh = test_setup["household"]
    cand = test_setup["candidate"]
    use_case = DiscardFinancialEntryUseCase(test_setup["hh_repo"], test_setup["entry_repo"])

    cmd = DiscardFinancialEntryCommand(
        household_id=hh.id,
        user_id="user-owner",
        entry_id=cand.id,
        reason="Mención duplicada",
    )
    discarded = use_case.execute(cmd)

    assert discarded.is_discarded()
    assert discarded.discarded_by == "user-owner"
    assert discarded.discard_reason == "Mención duplicada"


def test_only_approved_participate_in_official_reports(test_setup: dict) -> None:
    hh = test_setup["household"]
    hh_repo = test_setup["hh_repo"]
    entry_repo = test_setup["entry_repo"]
    cand = test_setup["candidate"]

    report_use_case = GetFinancialReportUseCase(hh_repo, entry_repo)
    approve_use_case = ApproveFinancialEntryUseCase(hh_repo, entry_repo)

    # 1. Before approval, candidate is Pending -> official total expense is 0.00
    report_before = report_use_case.execute(hh.id, "user-owner")
    assert report_before.total_expense == Decimal("0.00")
    assert report_before.approved_count == 0
    assert report_before.pending_count == 1

    # 2. Approve entry
    approve_use_case.execute(ApproveFinancialEntryCommand(hh.id, "user-owner", cand.id))

    # 3. After approval -> official total expense is 45000.00
    report_after = report_use_case.execute(hh.id, "user-owner")
    assert report_after.total_expense == Decimal("45000.00")
    assert report_after.approved_count == 1
    assert report_after.pending_count == 0
