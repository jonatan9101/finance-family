import io
import pytest
from backend.app.bootstrap import build_container, set_container
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient


@pytest.fixture
def client(tmp_path):
    db_file = str(tmp_path / "test_api.db")
    upload_dir = str(tmp_path / "uploads")
    container = build_container(db_path=db_file, storage_dir=upload_dir, force_mock_ai=True)
    set_container(container)
    return DirectAsgiClient(app)


def test_health_and_readiness(client: DirectAsgiClient):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    res_ready = client.get("/ready")
    assert res_ready.status_code == 200
    assert res_ready.json()["status"] == "ready"


def test_household_creation_and_listing(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-family-admin"}
    payload = {"name": "Familia Gómez", "default_currency": "COP"}

    res = client.post("/api/households", json=payload, headers=headers)
    assert res.status_code == 201
    data = res.json()
    assert data["name"] == "Familia Gómez"
    assert "user-family-admin" in data["members"]
    household_id = data["id"]

    # List households for user
    res_list = client.get("/api/households", headers=headers)
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 1
    assert any(h["id"] == household_id for h in res_list.json())


def test_import_whatsapp_and_review_lifecycle(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-family-admin"}
    # 1. Create household
    res_hh = client.post("/api/households", json={"name": "Hogar WhatsApp", "default_currency": "COP"}, headers=headers)
    household_id = res_hh.json()["id"]

    # 2. Upload WhatsApp conversation
    chat_content = (
        "15/11/2026, 10:00 - Carlos: Hola familia\n"
        "15/11/2026, 10:15 - Carlos: Pagué 45.000 de mercado en el Éxito\n"
        "15/11/2026, 11:00 - María: ¿Cuánto cuesta la luz?\n"
        "15/11/2026, 12:00 - Papá: Me consignaron 1.500.000 de salario\n"
    )
    files = {"file": ("_chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")}

    res_import = client.post(f"/api/households/{household_id}/imports/whatsapp", files=files, headers=headers)
    assert res_import.status_code == 201
    import_data = res_import.json()
    assert import_data["candidates_extracted"] >= 1
    assert import_data["status"] == "completed"

    # 3. List candidates (must all be Pending by domain invariant)
    res_moves = client.get(f"/api/households/{household_id}/movements?status=pending", headers=headers)
    assert res_moves.status_code == 200
    pending_items = res_moves.json()
    assert len(pending_items) >= 1
    assert all(item["review_status"] == "pending" for item in pending_items)

    first_entry = pending_items[0]
    entry_id = first_entry["id"]

    # 4. Approve movement
    res_app = client.post(f"/api/households/{household_id}/movements/{entry_id}/approve", headers=headers)
    assert res_app.status_code == 200
    approved_data = res_app.json()
    assert approved_data["review_status"] == "approved"
    assert approved_data["approved_by"] == "user-family-admin"

    # 5. Financial report reflects only approved movements
    res_rep = client.get(f"/api/households/{household_id}/reports/summary", headers=headers)
    assert res_rep.status_code == 200
    summary = res_rep.json()
    assert summary["approved_count"] == 1


def test_import_receipt_and_correct_movement(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-family-admin"}
    # 1. Create household
    res_hh = client.post("/api/households", json={"name": "Hogar Recibo", "default_currency": "COP"}, headers=headers)
    household_id = res_hh.json()["id"]

    # 2. Upload receipt image (with valid PNG binary magic bytes)
    image_bytes = b"\x89PNG\r\n\x1a\nSIMULATED_PNG_RECEIPT_HEADER_TOTAL_50000"
    files = {"file": ("recibo_almuerzo.png", io.BytesIO(image_bytes), "image/png")}

    res_import = client.post(f"/api/households/{household_id}/imports/receipt", files=files, headers=headers)
    assert res_import.status_code == 201
    receipt_data = res_import.json()
    assert receipt_data["candidate_created"] is True
    candidate_id = receipt_data["candidate_id"]

    # 3. Correct candidate movement
    correct_payload = {
        "amount": 55000.00,
        "category": "Alimentación",
        "description": "Almuerzo de trabajo corregido",
        "transaction_date": "2026-11-15",
        "currency": "COP",
    }
    res_correct = client.post(
        f"/api/households/{household_id}/movements/{candidate_id}/correct",
        json=correct_payload,
        headers=headers,
    )
    assert res_correct.status_code == 200
    corrected = res_correct.json()
    assert corrected["review_status"] == "pending"
    assert corrected["amount"] == "55000.00"
    assert corrected["description"] == "Almuerzo de trabajo corregido"

    # 4. Now approve the corrected movement
    res_app = client.post(f"/api/households/{household_id}/movements/{candidate_id}/approve", headers=headers)
    assert res_app.status_code == 200
    assert res_app.json()["review_status"] == "approved"


def test_discard_movement(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-family-admin"}
    res_hh = client.post("/api/households", json={"name": "Hogar Descarte", "default_currency": "COP"}, headers=headers)
    household_id = res_hh.json()["id"]

    chat_content = "15/11/2026, 10:15 - Carlos: Pagué 10.000 de café\n"
    files = {"file": ("chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")}
    client.post(f"/api/households/{household_id}/imports/whatsapp", files=files, headers=headers)

    pending_items = client.get(f"/api/households/{household_id}/movements?status=pending", headers=headers).json()
    entry_id = pending_items[0]["id"]

    # Discard movement
    res_discard = client.post(
        f"/api/households/{household_id}/movements/{entry_id}/discard",
        json={"reason": "Duplicado o gasto personal no compartido"},
        headers=headers,
    )
    assert res_discard.status_code == 200
    discarded = res_discard.json()
    assert discarded["review_status"] == "discarded"
    assert discarded["discard_reason"] == "Duplicado o gasto personal no compartido"


def test_tenant_isolation_unauthorized_access(client: DirectAsgiClient):
    # Admin creates household 1
    admin_headers = {"X-User-Id": "user-household-1-owner"}
    res_hh = client.post("/api/households", json={"name": "Hogar Secreto 1", "default_currency": "COP"}, headers=admin_headers)
    household_id = res_hh.json()["id"]

    # Attacker tries to read movements from household 1
    attacker_headers = {"X-User-Id": "attacker-user-external"}
    res_blocked = client.get(f"/api/households/{household_id}/movements", headers=attacker_headers)
    assert res_blocked.status_code == 403


def test_duplicate_receipt_and_whatsapp_blocked(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-dedup-admin"}
    res_hh = client.post("/api/households", json={"name": "Hogar Dedup", "default_currency": "COP"}, headers=headers)
    household_id = res_hh.json()["id"]

    # 1. First receipt upload succeeds (201)
    img_bytes = b"\x89PNG\r\n\x1a\nUNIQUE_RECEIPT_IMAGE_BYTES_FOR_DEDUP_TEST"
    res1 = client.post(
        f"/api/households/{household_id}/imports/receipt",
        files={"file": ("factura_farmacia.png", io.BytesIO(img_bytes), "image/png")},
        headers=headers,
    )
    assert res1.status_code == 201

    # 2. Uploading the exact same receipt again is blocked with 409 Conflict
    res2 = client.post(
        f"/api/households/{household_id}/imports/receipt",
        files={"file": ("factura_farmacia_copia.png", io.BytesIO(img_bytes), "image/png")},
        headers=headers,
    )
    assert res2.status_code == 409
    assert "duplicado" in res2.json()["detail"].lower()

    # Still only 1 movement created from the receipt
    moves = client.get(f"/api/households/{household_id}/movements", headers=headers).json()
    assert len(moves) == 1

    # 3. Re-uploading the exact same WhatsApp chat creates 0 duplicate movements
    chat_content = "15/11/2026, 10:15 - Carlos: Pagué 20.000 de almuerzo\n"
    res_wa1 = client.post(
        f"/api/households/{household_id}/imports/whatsapp",
        files={"file": ("chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")},
        headers=headers,
    )
    assert res_wa1.status_code == 201
    assert res_wa1.json()["candidates_extracted"] == 1

    res_wa2 = client.post(
        f"/api/households/{household_id}/imports/whatsapp",
        files={"file": ("chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")},
        headers=headers,
    )
    assert res_wa2.status_code == 201
    assert res_wa2.json()["candidates_extracted"] == 0

    moves_after = client.get(f"/api/households/{household_id}/movements", headers=headers).json()
    assert len(moves_after) == 2
