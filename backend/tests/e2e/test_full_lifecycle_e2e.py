import io
import os
from decimal import Decimal
import pytest
from backend.app.bootstrap import build_container, set_container
from backend.app.domain.shared.money import Money
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient


@pytest.fixture
def persistent_e2e_env(tmp_path):
    """Sets up a persistent SQLite database and upload storage directory on disk."""
    db_file = str(tmp_path / "e2e_finance.db")
    storage_dir = str(tmp_path / "e2e_storage")
    os.makedirs(storage_dir, exist_ok=True)

    container = build_container(db_path=db_file, storage_dir=storage_dir, force_mock_ai=True)
    set_container(container)
    client = DirectAsgiClient(app)

    return {
        "db_file": db_file,
        "storage_dir": storage_dir,
        "container": container,
        "client": client,
    }


def test_end_to_end_full_lifecycle(persistent_e2e_env):
    """
    Validates complete end-to-end lifecycle:
    1. Household creation & membership management
    2. WhatsApp TXT ingestion (messages, multiline, rules extraction, pending candidates)
    3. Receipt image ingestion with OCR (pending candidate)
    4. Review lifecycle: Approve, Correct, Discard with mandatory audit trace
    5. Official SQL financial reporting (strictly Approved entries participate)
    6. RAG & hybrid QA with verifiable citations and insufficient evidence detection
    7. CSV export of approved movements
    """
    client = persistent_e2e_env["client"]
    admin_id = "user_e2e_admin"
    member_id = "user_e2e_member"

    # ---------------------------------------------------------
    # 1. Household Creation & Member Addition
    # ---------------------------------------------------------
    res_hh = client.post(
        "/api/households",
        json={"name": "Familia González E2E", "default_currency": "USD"},
        headers={"X-User-Id": admin_id},
    )
    assert res_hh.status_code == 201
    hh_data = res_hh.json()
    household_id = hh_data["id"]
    assert hh_data["name"] == "Familia González E2E"
    assert hh_data["default_currency"] == "USD"
    assert admin_id in hh_data["members"]

    # Add member
    res_mem = client.post(
        f"/api/households/{household_id}/members",
        json={"user_id": member_id},
        headers={"X-User-Id": admin_id},
    )
    assert res_mem.status_code == 200
    assert member_id in res_mem.json()["members"]

    # ---------------------------------------------------------
    # 2. WhatsApp Ingestion
    # ---------------------------------------------------------
    chat_content = (
        "01/03/2026, 09:15 - Mamá: Hola familia\n"
        "01/03/2026, 10:30 - Mamá: Pagué 85.000 de compra en el supermercado para la semana\n"
        "02/03/2026, 08:45 - Papá: Recibí una transferencia de 2.500.000 por el salario mensual\n"
        "02/03/2026, 12:00 - Mamá: ¿Cuánto crees que costará la reparación del auto?\n"
        "02/03/2026, 15:30 - Papá: El mes que viene compraré una laptop nueva por 800.000\n"
    )
    res_wa = client.post(
        f"/api/households/{household_id}/imports/whatsapp",
        files={"file": ("familia_chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")},
        headers={"X-User-Id": admin_id},
    )
    assert res_wa.status_code == 201
    wa_result = res_wa.json()
    assert wa_result["candidates_extracted"] == 2
    assert wa_result["status"] in ("completed", "completed_with_warnings")

    # ---------------------------------------------------------
    # 3. Receipt Image Ingestion (OCR)
    # ---------------------------------------------------------
    receipt_fake_bytes = b"\x89PNG\r\n\x1a\nFAKE_IMAGE_RECEIPT_CONTENT_DROGUERIA_REBAJA_47000"
    res_rec = client.post(
        f"/api/households/{household_id}/imports/receipt",
        files={"file": ("factura_farmacia.png", io.BytesIO(receipt_fake_bytes), "image/png")},
        headers={"X-User-Id": admin_id},
    )
    assert res_rec.status_code == 201
    rec_result = res_rec.json()
    assert rec_result["status"] in ("completed", "completed_with_warnings")

    # ---------------------------------------------------------
    # 4. Review Lifecycle: Pending -> Approve / Correct / Discard
    # ---------------------------------------------------------
    # Fetch pending movements
    res_pending = client.get(
        f"/api/households/{household_id}/movements?status=pending",
        headers={"X-User-Id": admin_id},
    )
    assert res_pending.status_code == 200
    pending_items = res_pending.json()
    assert len(pending_items) >= 2

    # Identify the movements
    expense_item = next((m for m in pending_items if "85000" in m["amount"]), None)
    income_item = next((m for m in pending_items if "2500000" in m["amount"]), None)

    assert expense_item is not None, "Expense item from chat must be present"
    assert income_item is not None, "Income item from chat must be present"
    assert expense_item["review_status"] == "pending"
    assert income_item["review_status"] == "pending"

    # Action 1: Approve Expense
    res_app_1 = client.post(
        f"/api/households/{household_id}/movements/{expense_item['id']}/approve",
        headers={"X-User-Id": admin_id},
    )
    assert res_app_1.status_code == 200
    assert res_app_1.json()["review_status"] == "approved"
    assert res_app_1.json()["approved_by"] == admin_id

    # Action 2: Correct Income (change category & description)
    res_corr = client.patch(
        f"/api/households/{household_id}/movements/{income_item['id']}/correct",
        json={
            "category": "Salario y Nomina",
            "description": "Salario mensual transferido y verificado",
            "amount": "2500000.00",
            "transaction_date": "2026-03-02",
            "currency": "USD",
        },
        headers={"X-User-Id": admin_id},
    )
    assert res_corr.status_code == 200
    corrected = res_corr.json()
    assert corrected["category"] == "Salario y Nomina"
    assert corrected["description"] == "Salario mensual transferido y verificado"
    assert corrected["review_status"] == "pending"

    # Approve Corrected Income by Member
    res_app_2 = client.post(
        f"/api/households/{household_id}/movements/{income_item['id']}/approve",
        headers={"X-User-Id": member_id},
    )
    assert res_app_2.status_code == 200
    assert res_app_2.json()["review_status"] == "approved"
    assert res_app_2.json()["approved_by"] == member_id

    # If an OCR candidate was extracted, discard it with reason; if not, create one to test discard
    remaining_pending = client.get(
        f"/api/households/{household_id}/movements?status=pending",
        headers={"X-User-Id": admin_id},
    ).json()

    if remaining_pending:
        discard_target_id = remaining_pending[0]["id"]
    else:
        # Create a manual test pending entry to verify discard
        from backend.app.domain.financial_entry.financial_entry import FinancialEntry
        from backend.app.domain.shared.category import Category
        from backend.app.domain.shared.enums import MovementType
        from backend.app.domain.shared.transaction_date import TransactionDate
        container = persistent_e2e_env["container"]
        extra_entry = FinancialEntry.create_candidate(
            household_id=household_id,
            movement_type=MovementType.EXPENSE,
            amount=Money("42.25", "USD"),
            transaction_date=TransactionDate("2026-03-03"),
            category=Category.from_string("Salud"),
            description="Medicamentos farmacia",
        )
        container.financial_entry_repo.save(extra_entry)
        discard_target_id = extra_entry.id

    # Action 3: Discard with Reason
    res_disc = client.post(
        f"/api/households/{household_id}/movements/{discard_target_id}/discard",
        json={"reason": "Reembolsado íntegramente por seguro de salud"},
        headers={"X-User-Id": admin_id},
    )
    assert res_disc.status_code == 200
    disc_data = res_disc.json()
    assert disc_data["review_status"] == "discarded"
    assert disc_data["discard_reason"] == "Reembolsado íntegramente por seguro de salud"

    # ---------------------------------------------------------
    # 5. Official SQL Reports (Strict Source of Truth)
    # ---------------------------------------------------------
    res_rep = client.get(
        f"/api/households/{household_id}/reports/summary",
        headers={"X-User-Id": admin_id},
    )
    assert res_rep.status_code == 200
    summary = res_rep.json()

    assert Decimal(summary["total_income"]) == Decimal("2500000.00")
    assert Decimal(summary["total_expense"]) == Decimal("85000.00")
    assert Decimal(summary["net_balance"]) == Decimal("2415000.00")
    assert summary["approved_count"] == 2
    assert summary["discarded_count"] >= 1
    assert summary["pending_count"] == 0

    # ---------------------------------------------------------
    # 6. RAG & Hybrid QA with Verifiable Citations
    # ---------------------------------------------------------
    # Query A: Document / contextual search
    res_q1 = client.post(
        f"/api/households/{household_id}/ai/ask",
        json={"question": "¿Cuánto gastó Mamá en el supermercado y qué compró?"},
        headers={"X-User-Id": admin_id},
    )
    assert res_q1.status_code == 200
    q1_data = res_q1.json()
    assert len(q1_data["citations"]) > 0
    assert any("supermercado" in c["snippet"].lower() or "85" in c["snippet"] for c in q1_data["citations"])
    assert any(c["title_or_sender"] in ("Mamá", "Papá", "familia_chat.txt") for c in q1_data["citations"])

    # Query B: Official Financial Balance via AI router
    res_q2 = client.post(
        f"/api/households/{household_id}/ai/ask",
        json={"question": "¿Cuál es el balance actual del hogar?"},
        headers={"X-User-Id": admin_id},
    )
    assert res_q2.status_code == 200
    q2_data = res_q2.json()
    assert "2415000.00" in q2_data["answer"] or (q2_data.get("sql_data") and q2_data["sql_data"].get("net_balance") == "2415000.00")

    # Query C: Insufficient evidence detection
    res_q3 = client.post(
        f"/api/households/{household_id}/ai/ask",
        json={"question": "¿Cuánto costó la membresía del gimnasio?"},
        headers={"X-User-Id": admin_id},
    )
    assert res_q3.status_code == 200
    q3_data = res_q3.json()
    # Must explicitly state insufficient evidence or context
    assert any(
        term in q3_data["answer"].lower()
        for term in ["no hay evidencia", "no se encontró", "insuficiente", "no contiene"]
    )

    # ---------------------------------------------------------
    # 7. CSV Export
    # ---------------------------------------------------------
    res_csv = client.get(
        f"/api/households/{household_id}/exports/csv",
        headers={"X-User-Id": admin_id},
    )
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.headers["content-type"]
    assert "attachment; filename=" in res_csv.headers["content-disposition"]
    csv_text = res_csv.text
    # Should contain headers
    assert "ID,Fecha,Tipo,Monto,Moneda,Categoría,Descripción,Estado,Aprobado Por" in csv_text
    # Should contain approved movements
    assert "2500000.00" in csv_text
    assert "85000.00" in csv_text
    # Discarded movement must NOT be in official CSV export
    assert "42.25" not in csv_text


def test_persistence_and_restart_simulation(persistent_e2e_env):
    """
    Validates data durability and persistence across application restart:
    1. Write data using container 1
    2. Tear down in-memory references and simulate restart
    3. Boot brand new container 2 connecting to the same on-disk SQLite database
    4. Assert all households, members, import batches, movements, and financial calculations persist accurately.
    """
    db_file = persistent_e2e_env["db_file"]
    storage_dir = persistent_e2e_env["storage_dir"]
    client_initial = persistent_e2e_env["client"]

    # 1. Setup persistent household & movements
    res = client_initial.post(
        "/api/households",
        json={"name": "Hogar Persistencia", "default_currency": "EUR"},
        headers={"X-User-Id": "user_restart"},
    )
    hh_data = res.json()
    hh_id = hh_data["id"]
    default_account_id = hh_data["accounts"][0]["id"]

    # Add a movement and approve it
    from backend.app.domain.financial_entry.financial_entry import FinancialEntry
    from backend.app.domain.shared.category import Category
    from backend.app.domain.shared.enums import MovementType
    from backend.app.domain.shared.transaction_date import TransactionDate

    entry1 = FinancialEntry.create_candidate(
        household_id=hh_id,
        movement_type=MovementType.INCOME,
        amount=Money("3200.00", "EUR"),
        transaction_date=TransactionDate("2026-03-01"),
        category=Category("Salario e Ingresos"),
        description="Ingreso nómina persistente",
    )
    entry1.approve("user_restart", account_id=default_account_id)

    entry2 = FinancialEntry.create_candidate(
        household_id=hh_id,
        movement_type=MovementType.EXPENSE,
        amount=Money("150.00", "EUR"),
        transaction_date=TransactionDate("2026-03-02"),
        category=Category("Alimentación"),
        description="Compra mercado persistente",
    )
    entry2.approve("user_restart", account_id=default_account_id)

    entry3 = FinancialEntry.create_candidate(
        household_id=hh_id,
        movement_type=MovementType.EXPENSE,
        amount=Money("50.00", "EUR"),
        transaction_date=TransactionDate("2026-03-03"),
        category=Category("Transporte"),
        description="Gasto descartado",
    )
    entry3.discard(user_id="user_restart", reason="Recibo inválido")

    # Save to disk using container 1
    container_1 = persistent_e2e_env["container"]
    container_1.financial_entry_repo.save(entry1)
    container_1.financial_entry_repo.save(entry2)
    container_1.financial_entry_repo.save(entry3)

    # ---------------------------------------------------------
    # 2. SIMULATE APPLICATION RESTART
    # ---------------------------------------------------------
    # Delete / reset container reference
    set_container(None)

    # Boot brand new container with fresh connections
    container_2 = build_container(db_path=db_file, storage_dir=storage_dir, force_mock_ai=True)
    set_container(container_2)
    client_after_restart = DirectAsgiClient(app)

    # ---------------------------------------------------------
    # 3. VERIFY RESTORED STATE
    # ---------------------------------------------------------
    # Household persists
    res_hh = client_after_restart.get(f"/api/households/{hh_id}", headers={"X-User-Id": "user_restart"})
    assert res_hh.status_code == 200
    assert res_hh.json()["name"] == "Hogar Persistencia"
    assert res_hh.json()["default_currency"] == "EUR"
    assert "user_restart" in res_hh.json()["members"]

    # Movements persist with exact states & amounts
    res_moves = client_after_restart.get(f"/api/households/{hh_id}/movements", headers={"X-User-Id": "user_restart"})
    assert res_moves.status_code == 200
    moves = res_moves.json()
    assert len(moves) == 3

    # Check each movement
    app_moves = [m for m in moves if m["review_status"] == "approved"]
    disc_moves = [m for m in moves if m["review_status"] == "discarded"]
    assert len(app_moves) == 2
    assert len(disc_moves) == 1
    assert disc_moves[0]["discard_reason"] == "Recibo inválido"

    # Official SQL report persists and calculates accurately from fresh database
    res_rep = client_after_restart.get(f"/api/households/{hh_id}/reports/summary", headers={"X-User-Id": "user_restart"})
    assert res_rep.status_code == 200
    rep = res_rep.json()
    assert Decimal(rep["total_income"]) == Decimal("3200.00")
    assert Decimal(rep["total_expense"]) == Decimal("150.00")
    assert Decimal(rep["net_balance"]) == Decimal("3050.00")
    assert rep["approved_count"] == 2
    assert rep["discarded_count"] == 1
    assert rep["pending_count"] == 0
