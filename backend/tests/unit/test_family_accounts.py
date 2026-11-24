import pytest
from backend.app.application.use_cases.financial_entries.approve_entry import (
    ApproveFinancialEntryCommand,
    ApproveFinancialEntryUseCase,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import AccountStatus, AccountType, MovementType
from backend.app.domain.shared.exceptions import InvariantViolationException
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository


def test_household_aggregate_encapsulates_accounts() -> None:
    hh = Household.create(name="Familia Pérez", creator_user_id="user-1", default_currency="COP")
    # Default account created automatically by Household Aggregate Root
    assert len(hh.list_accounts()) == 1
    default_acc = hh.get_default_account()
    assert default_acc is not None
    assert default_acc.name == "Cuenta Principal"
    assert default_acc.is_active()

    # Add second account via Aggregate Root
    nequi = hh.add_account(
        name="Nequi Mamá",
        account_type=AccountType.DIGITAL_WALLET,
        institution="Nequi",
        last4="7880",
    )
    assert len(hh.list_accounts()) == 2
    assert hh.find_account_by_last4("7880").id == nequi.id

    # Duplicate active account name forbidden
    with pytest.raises(InvariantViolationException, match="already exists"):
        hh.add_account(name="nequi mamá", account_type=AccountType.DIGITAL_WALLET)

    # Can deactivate when more than one active account exists
    hh.deactivate_account(nequi.id)
    assert nequi.status == AccountStatus.INACTIVE

    # Cannot deactivate the last remaining active account
    with pytest.raises(InvariantViolationException, match="at least one active account"):
        hh.deactivate_account(default_acc.id)


def test_approve_requires_valid_active_account_from_same_household() -> None:
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)

    h1 = Household.create(name="Hogar 1", creator_user_id="user-1")
    acc_bancolombia = h1.add_account(name="Bancolombia Ahorros", account_type=AccountType.SAVINGS, last4="3408")
    acc_inactive = h1.add_account(name="Cuenta Vieja", account_type=AccountType.CHECKING)
    h1.deactivate_account(acc_inactive.id)
    hh_repo.save(h1)

    h2 = Household.create(name="Hogar 2", creator_user_id="user-2")
    hh_repo.save(h2)
    other_hh_account = h2.get_default_account()

    entry = FinancialEntry.create_candidate(
        household_id=h1.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(50000, "COP"),
        transaction_date=TransactionDate("2026-11-23"),
        description="Pago supermercado",
        category=Category("Alimentación"),
    )
    entry_repo.save(entry)

    uc = ApproveFinancialEntryUseCase(hh_repo, entry_repo)

    # 1. Cross-household account rejected through Household Aggregate Root
    with pytest.raises(InvariantViolationException, match="does not belong to household"):
        uc.execute(
            ApproveFinancialEntryCommand(
                household_id=h1.id,
                user_id="user-1",
                entry_id=entry.id,
                account_id=other_hh_account.id,
            )
        )

    # 2. Inactive account rejected
    with pytest.raises(InvariantViolationException, match="is inactive"):
        uc.execute(
            ApproveFinancialEntryCommand(
                household_id=h1.id,
                user_id="user-1",
                entry_id=entry.id,
                account_id=acc_inactive.id,
            )
        )

    # 3. Valid active account from same household succeeds and persists
    approved = uc.execute(
        ApproveFinancialEntryCommand(
            household_id=h1.id,
            user_id="user-1",
            entry_id=entry.id,
            account_id=acc_bancolombia.id,
        )
    )
    assert approved.is_approved()
    assert approved.account_id == acc_bancolombia.id

    reloaded = entry_repo.get_by_id(h1.id, entry.id)
    assert reloaded is not None
    assert reloaded.account_id == acc_bancolombia.id


def test_household_matches_account_from_receipt_and_whatsapp_text() -> None:
    hh = Household.create(name="Familia Espinosa", creator_user_id="user-1")
    acc_7880 = hh.add_account(name="Bancolombia 7880", account_type=AccountType.SAVINGS, institution="Bancolombia", last4="7880")
    acc_3408 = hh.add_account(name="Ahorros Bre-B", account_type=AccountType.SAVINGS, institution="Bancolombia", last4="3408")
    acc_nequi = hh.add_account(name="Nequi", account_type=AccountType.DIGITAL_WALLET, institution="Nequi")

    # 1. Bancolombia transfer receipt (*7880 in Producto origen, even with Nequi in Producto destino)
    bancolombia_txt = (
        "¡Transferencia exitosa!\nValor de la transferencia\n$ 400.000\n"
        "Producto destino\nEliana Gil Quigua\nNequi\n3156014619\n"
        "Producto origen\nCuenta de Ahorros\nAhorros\n*7880"
    )
    assert hh.match_account_from_text(bancolombia_txt).id == acc_7880.id

    # 2. Bre-B receipt (+3408 OCR misread of *3408 in ¿De dónde salió?)
    breb_txt = (
        "BreB |\n¡Pago exitoso!\nValor del pago\n$10.000\n"
        "¿A quién le llegó la plata?\nPunto de venta Oro rosa\n"
        "¿De dónde salió?\nAhorros\nCuenta de Ahorros +3408"
    )
    assert hh.match_account_from_text(breb_txt).id == acc_3408.id

    # 3. PSE receipt (**** 7880 in Producto origen)
    pse_txt = "Pagos PSE\nComercio: NU\nProducto origen: Cuenta de ahorros **** 7880\nTotal pagado: $ 4.622.596,47 COP"
    assert hh.match_account_from_text(pse_txt).id == acc_7880.id

    # 4. WhatsApp chat mentioning account name
    wa_txt = "Pagué 45.000 de mercado con Nequi"
    assert hh.match_account_from_text(wa_txt).id == acc_nequi.id
