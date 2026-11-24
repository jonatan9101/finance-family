import io
import pytest
from backend.app.bootstrap import build_container, set_container
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient


@pytest.fixture
def client(tmp_path):
    db_file = str(tmp_path / "test_api_ai.db")
    upload_dir = str(tmp_path / "uploads_ai")
    container = build_container(db_path=db_file, storage_dir=upload_dir, force_mock_ai=True)
    set_container(container)
    return DirectAsgiClient(app)


def test_ask_sql_and_rag_questions_and_export_csv(client: DirectAsgiClient):
    headers = {"X-User-Id": "user-qa-123"}

    # 1. Create household
    res_hh = client.post("/api/households", json={"name": "Hogar Consultas IA", "default_currency": "COP"}, headers=headers)
    household_id = res_hh.json()["id"]

    # 2. Import chat
    chat_content = (
        "15/11/2026, 09:00 - Carlos: Pagué 45.000 de mercado en el Éxito\n"
        "15/11/2026, 12:00 - Mamá: Me consignaron 1.500.000 de salario\n"
        "15/11/2026, 14:00 - Papá: Acordamos pagar la matrícula del colegio la próxima semana\n"
    )
    files = {"file": ("chat.txt", io.BytesIO(chat_content.encode("utf-8")), "text/plain")}
    res_imp = client.post(f"/api/households/{household_id}/imports/whatsapp", files=files, headers=headers)
    assert res_imp.status_code == 201

    # 3. Approve the candidate so SQL has approved movements
    pending = client.get(f"/api/households/{household_id}/movements?status=pending", headers=headers).json()
    assert len(pending) >= 1
    for item in pending:
        client.post(f"/api/households/{household_id}/movements/{item['id']}/approve", headers=headers)

    # 4. Ask SQL Question
    sql_req = {"question": "¿Cuánto gastamos en total y cuál es el saldo?", "top_k": 5}
    res_sql = client.post(f"/api/households/{household_id}/ai/ask", json=sql_req, headers=headers)
    assert res_sql.status_code == 200
    sql_data = res_sql.json()
    assert sql_data["query_type"] == "sql"
    assert sql_data["has_sufficient_evidence"] is True
    assert sql_data["sql_data"]["approved_count"] >= 1
    assert "45,000.00" in sql_data["answer"]

    # 5. Ask RAG Question with citations
    rag_req = {"question": "¿Quién mencionó el mercado en la conversación?", "top_k": 3}
    res_rag = client.post(f"/api/households/{household_id}/ai/ask", json=rag_req, headers=headers)
    assert res_rag.status_code == 200
    rag_data = res_rag.json()
    assert rag_data["query_type"] == "rag"
    assert rag_data["has_sufficient_evidence"] is True
    assert len(rag_data["citations"]) >= 1
    assert rag_data["citations"][0]["title_or_sender"] == "Carlos"

    # 6. Ask Question with Insufficient Evidence
    insufficient_req = {"question": "¿Cuánto costó el hotel en París?", "top_k": 3}
    res_insuf = client.post(f"/api/households/{household_id}/ai/ask", json=insufficient_req, headers=headers)
    assert res_insuf.status_code == 200
    insuf_data = res_insuf.json()
    assert insuf_data["has_sufficient_evidence"] is False
    assert "No se encontró evidencia suficiente" in insuf_data["answer"]

    # 7. Export approved movements to CSV
    res_csv = client.get(f"/api/households/{household_id}/exports/csv", headers=headers)
    assert res_csv.status_code == 200
    assert res_csv.headers["content-type"].startswith("text/csv")
    csv_lines = res_csv.text.strip().split("\n")
    assert len(csv_lines) >= 2  # Header + at least 1 record
    assert "ID,Fecha,Tipo,Monto,Moneda,Categoría,Descripción,Estado,Aprobado Por,Fecha Aprobación,Fuente" in csv_lines[0]
    assert "45000.00" in res_csv.text
