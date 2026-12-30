from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid
import httpx
import jwt
import pytest
from backend.app.api.dependencies import normalize_user_id
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    FileValidationRule,
    InvalidFileException,
    StorageException,
)
from backend.app.bootstrap import build_container, set_container
from backend.app.infrastructure.persistence.database import Database, is_postgres_url
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.app.infrastructure.storage.supabase_storage import SupabaseStorageAdapter
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient


def test_file_validation_rule_allows_webp() -> None:
    rule = FileValidationRule()
    assert "image/webp" in rule.allowed_mime_types
    assert {"text/plain", "image/jpeg", "image/jpg", "image/png", "image/webp", "application/pdf"}.issubset(
        rule.allowed_mime_types
    )


def test_supabase_storage_adapter_requires_credentials() -> None:
    with pytest.raises(ValueError, match="supabase_url"):
        SupabaseStorageAdapter(supabase_url="", service_role_key="secret")
    with pytest.raises(ValueError, match="service_role_key"):
        SupabaseStorageAdapter(supabase_url="http://127.0.0.1:54321", service_role_key="")


def test_supabase_storage_adapter_full_http_lifecycle() -> None:
    stored_objects: dict[str, tuple[bytes, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("apikey") == "test-service-role-key"
        assert request.headers.get("Authorization") == "Bearer test-service-role-key"
        path = request.url.path

        if request.method == "POST" and path.startswith("/storage/v1/object/sign/family-finance-files/"):
            obj_path = path.removeprefix("/storage/v1/object/sign/family-finance-files/")
            if obj_path not in stored_objects:
                return httpx.Response(404, json={"error": "not_found"})
            return httpx.Response(
                200,
                json={"signedURL": f"/object/sign/family-finance-files/{obj_path}?token=signed-abc"},
            )

        if request.method == "POST" and path.startswith("/storage/v1/object/family-finance-files/"):
            obj_path = path.removeprefix("/storage/v1/object/family-finance-files/")
            stored_objects[obj_path] = (request.content, request.headers.get("content-type", ""))
            return httpx.Response(200, json={"Key": f"family-finance-files/{obj_path}"})

        if request.method == "GET" and path.startswith("/storage/v1/object/family-finance-files/"):
            obj_path = path.removeprefix("/storage/v1/object/family-finance-files/")
            if obj_path not in stored_objects:
                return httpx.Response(404, json={"error": "not_found"})
            data, ctype = stored_objects[obj_path]
            return httpx.Response(200, content=data, headers={"content-type": ctype})

        if request.method == "DELETE" and path.startswith("/storage/v1/object/family-finance-files/"):
            obj_path = path.removeprefix("/storage/v1/object/family-finance-files/")
            if obj_path not in stored_objects:
                return httpx.Response(404, json={"error": "not_found"})
            del stored_objects[obj_path]
            return httpx.Response(200, json={"message": "Successfully deleted"})

        return httpx.Response(500, json={"error": "unexpected route"})

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = SupabaseStorageAdapter(
        supabase_url="http://127.0.0.1:54321",
        service_role_key="test-service-role-key",
        bucket_name="family-finance-files",
        client=mock_client,
    )

    hh_id = str(uuid.uuid4())
    webp_bytes = b"RIFF\x00\x00\x00\x00WEBPfake-receipt"
    rel_path = adapter.save_file(
        household_id=hh_id,
        filename="comprobante.webp",
        content=webp_bytes,
        mime_type="image/webp",
        subfolder="receipts",
    )
    assert rel_path.startswith(f"{hh_id}/receipts/")
    assert rel_path.endswith("comprobante.webp")

    # Download
    assert adapter.get_file(rel_path) == webp_bytes

    # Signed URL
    signed_url = adapter.get_signed_url(rel_path, expires_in_seconds=120)
    assert signed_url.startswith("http://127.0.0.1:54321/storage/v1/object/sign/family-finance-files/")
    assert "token=signed-abc" in signed_url

    # Delete
    assert adapter.delete_file(rel_path) is True
    assert adapter.delete_file(rel_path) is False

    # Missing file raises FileNotFoundStorageException
    with pytest.raises(FileNotFoundStorageException):
        adapter.get_file(rel_path)

    # Path traversal blocked
    with pytest.raises(InvalidFileException, match="traversal"):
        adapter.get_file(f"{hh_id}/../../etc/passwd")

    # Disallowed MIME blocked before HTTP call
    with pytest.raises(InvalidFileException, match="not allowed"):
        adapter.save_file(hh_id, "bad.exe", b"MZ", "application/x-msdownload")


def test_supabase_storage_adapter_error_does_not_leak_service_key() -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal failure")

    secret = "super-secret-service-role-key-99999"
    adapter = SupabaseStorageAdapter(
        supabase_url="http://127.0.0.1:54321",
        service_role_key=secret,
        client=httpx.Client(transport=httpx.MockTransport(failing_handler)),
    )
    with pytest.raises(StorageException) as exc_info:
        adapter.save_file(str(uuid.uuid4()), "r.png", b"PNG", "image/png")
    assert secret not in str(exc_info.value)


def test_database_engine_detection_and_query_adaptation() -> None:
    assert is_postgres_url("postgresql://postgres:postgres@127.0.0.1:54322/postgres") is True
    assert is_postgres_url("postgres://user:pass@localhost:5432/db") is True
    assert is_postgres_url(":memory:") is False

    pg_db = Database(database_url="postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    assert pg_db.is_postgres is True
    assert pg_db.engine == "postgresql"
    assert pg_db.placeholder == "%s"
    assert pg_db.adapt_query("SELECT * FROM households WHERE id = ? AND status = ?;") == (
        "SELECT * FROM households WHERE id = %s AND status = %s;"
    )

    sqlite_db = Database(db_path=":memory:")
    assert sqlite_db.is_postgres is False
    assert sqlite_db.engine == "sqlite"
    assert sqlite_db.placeholder == "?"
    assert sqlite_db.adapt_query("SELECT * FROM households WHERE id = ?;") == (
        "SELECT * FROM households WHERE id = ?;"
    )


def test_bootstrap_wires_postgres_and_supabase_storage_from_env(monkeypatch, tmp_path) -> None:
    # 1. Explicit SQLite & storage_dir remain isolated for fast unit tests
    c_unit = build_container(db_path=":memory:", storage_dir=str(tmp_path), force_mock_ai=True)
    assert c_unit.db.engine == "sqlite"
    assert isinstance(c_unit.file_storage, LocalStorageAdapter)

    # 2. DATABASE_URL + SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY auto-wire Postgres + SupabaseStorageAdapter
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:54321")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "local-service-role-key")
    monkeypatch.setenv("USE_MOCK_AI", "true")
    monkeypatch.setenv("USE_MOCK_OCR", "true")

    c_prod = build_container(force_mock_ai=False)
    assert c_prod.db.engine == "postgresql"
    assert isinstance(c_prod.file_storage, SupabaseStorageAdapter)
    assert c_prod.file_storage.bucket_name == "family-finance-files"


def test_normalize_user_id_uuid5_deterministic_for_postgres() -> None:
    valid_uuid = "11111111-2222-3333-4444-555555555555"
    assert normalize_user_id(valid_uuid, is_postgres=True) == valid_uuid
    assert normalize_user_id("user-default", is_postgres=False) == "user-default"

    expected_uuid5 = str(uuid.uuid5(uuid.NAMESPACE_DNS, "user-family-admin"))
    assert normalize_user_id("user-family-admin", is_postgres=True) == expected_uuid5
    assert normalize_user_id("user-family-admin", is_postgres=True) == expected_uuid5


def test_jwt_bearer_auth_validation_and_ready_endpoint(monkeypatch, tmp_path) -> None:
    container = build_container(
        db_path=str(tmp_path / "auth_test.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)

    # /ready returns engine and never leaks credentials
    res_ready = client.get("/ready")
    assert res_ready.status_code == 200
    assert res_ready.json() == {"status": "ready", "database": "connected", "engine": "sqlite"}

    # Simulate DB failure on /ready -> 503 with zero secret leakage
    def broken_ping() -> bool:
        raise RuntimeError("could not connect to postgresql://postgres:supersecret@127.0.0.1:54322/postgres")

    monkeypatch.setattr(container.db, "ping", broken_ping)
    res_unready = client.get("/ready")
    assert res_unready.status_code == 503
    assert "supersecret" not in res_unready.text
    assert "postgresql://" not in res_unready.text
    assert res_unready.json()["status"] == "not_ready"

    # JWT validation when SUPABASE_JWT_SECRET is set
    jwt_secret = "super-secret-jwt-token-with-at-least-32-characters-long"
    monkeypatch.setenv("SUPABASE_JWT_SECRET", jwt_secret)
    user_uuid = str(uuid.uuid4())
    valid_token = jwt.encode(
        {
            "sub": user_uuid,
            "aud": "authenticated",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        jwt_secret,
        algorithm="HS256",
    )

    res_hh = client.post(
        "/api/households",
        json={"name": "Hogar JWT", "default_currency": "COP"},
        headers={"Authorization": f"Bearer {valid_token}"},
    )
    assert res_hh.status_code == 201
    assert user_uuid in res_hh.json()["members"]

    # Invalid signature -> 401
    bad_token = jwt.encode({"sub": user_uuid}, "wrong-secret-key-with-at-least-32-chars", algorithm="HS256")
    res_bad = client.get("/api/households", headers={"Authorization": f"Bearer {bad_token}"})
    assert res_bad.status_code == 401

    # Expired token -> 401
    expired_token = jwt.encode(
        {
            "sub": user_uuid,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        jwt_secret,
        algorithm="HS256",
    )
    res_exp = client.get("/api/households", headers={"Authorization": f"Bearer {expired_token}"})
    assert res_exp.status_code == 401


def test_parity_migration_sql_contains_required_schema_and_rls() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    migration_file = repo_root / "supabase" / "migrations" / "20261219000001_parity_rls_and_storage.sql"
    assert migration_file.is_file()
    sql = migration_file.read_text(encoding="utf-8")

    for expected in (
        "line_number INT",
        "is_system_message BOOLEAN NOT NULL DEFAULT FALSE",
        "attachment_name TEXT",
        "idx_source_items_hh_hash",
        "ON public.accounts",
        "ON public.household_members",
        "ON storage.objects",
        "public.is_household_member",
        "image/webp",
    ):
        assert expected in sql, f"Missing '{expected}' in parity migration"


class _FakePgCursor:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _RecordingPgConnection:
    def __init__(self, responder) -> None:
        self.executed: list[tuple[str, tuple]] = []
        self._responder = responder

    def execute(self, query: str, params=()):
        self.executed.append((query, tuple(params) if params is not None else ()))
        return _FakePgCursor(self._responder(query, params))


def test_postgres_mode_repositories_sql_syntax_and_native_types(monkeypatch) -> None:
    from contextlib import contextmanager
    from datetime import date
    from decimal import Decimal
    from backend.app.domain.document_chunk.document_chunk import DocumentChunk
    from backend.app.domain.financial_entry.financial_entry import FinancialEntry
    from backend.app.domain.household.household import Household
    from backend.app.domain.shared.category import Category
    from backend.app.domain.shared.enums import MovementType, SourceType
    from backend.app.domain.shared.money import Money
    from backend.app.domain.shared.transaction_date import TransactionDate
    from backend.app.domain.source_item.source_item import SourceItem
    from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
    from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
    from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
    from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
    from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository

    pg_db = Database(database_url="postgresql://postgres:postgres@127.0.0.1:54322/postgres")
    now = datetime.now(timezone.utc)
    hh_uuid = uuid.uuid4()
    user_uuid = uuid.uuid4()
    acc_uuid = uuid.uuid4()
    batch_uuid = uuid.uuid4()
    si_uuid = uuid.uuid4()
    entry_uuid = uuid.uuid4()
    chunk_uuid = uuid.uuid4()

    def responder(query: str, params):
        q = query.lower()
        if "from households where id" in q:
            return [{
                "id": hh_uuid,
                "name": "Hogar PG",
                "status": "active",
                "default_currency": "COP",
                "created_at": now,
                "updated_at": None,
            }]
        if "from household_members where household_id" in q:
            return [{"user_id": user_uuid, "role": "admin"}]
        if "from accounts where household_id" in q:
            return [{
                "id": acc_uuid,
                "household_id": hh_uuid,
                "name": "Cuenta Principal",
                "account_type": "savings",
                "currency": "COP",
                "institution": "Bancolombia",
                "last4": "7880",
                "status": "active",
                "created_at": now,
                "updated_at": None,
            }]
        if "from financial_entries fe" in q:
            return [{
                "id": entry_uuid,
                "household_id": hh_uuid,
                "account_id": acc_uuid,
                "source_item_id": si_uuid,
                "movement_type": "expense",
                "amount": Decimal("45000.50"),
                "currency": "COP",
                "transaction_date": date(2026, 11, 23),
                "description": "Mercado PG",
                "category": "Alimentación",
                "review_status": "approved",
                "extraction_method": "rules",
                "confidence": Decimal("0.95"),
                "notes": None,
                "approved_by": str(user_uuid),
                "approved_at": now,
                "discarded_by": None,
                "discarded_at": None,
                "discard_reason": None,
                "created_at": now,
                "updated_at": now,
                "si_source_type": "image",
                "si_storage_path": f"{hh_uuid}/receipts/recibo.webp",
                "si_sender": None,
                "si_original_text": "",
                "si_extracted_text": "Total pagado: $45.000,50",
            }]
        if "match_document_chunks" in q:
            return [{
                "id": chunk_uuid,
                "chunk_id": chunk_uuid,
                "source_item_id": si_uuid,
                "content": "Pagué 45.000 de mercado en el Éxito",
                "metadata": {"sender": "Carlos"},
                "similarity": 0.91234,
            }]
        if "text_search_document_chunks" in q:
            return [{
                "id": chunk_uuid,
                "source_item_id": si_uuid,
                "content": "Pagué 45.000 de mercado en el Éxito",
                "metadata": {"sender": "Carlos"},
                "rank": 0.6079,
            }]
        return []

    fake_conn = _RecordingPgConnection(responder)

    @contextmanager
    def fake_connect(*, write: bool = False):
        yield fake_conn

    monkeypatch.setattr(pg_db, "connect", fake_connect)

    # 1. Household repo: atomic save + native UUID/datetime hydration + invalid UUID safety
    hh_repo = SqlHouseholdRepository(pg_db)
    h = Household.create(name="Hogar PG", creator_user_id=str(user_uuid))
    hh_repo.save(h)
    assert any("ON CONFLICT (household_id, user_id) DO UPDATE" in q for q, _ in fake_conn.executed)
    assert not any("INSERT OR IGNORE" in q for q, _ in fake_conn.executed)
    assert not any("?" in q for q, _ in fake_conn.executed)

    hydrated_hh = hh_repo.get_by_id(str(hh_uuid))
    assert hydrated_hh is not None
    assert hydrated_hh.id == str(hh_uuid)
    assert str(user_uuid) in hydrated_hh.members
    assert hydrated_hh.accounts[0].id == str(acc_uuid)
    assert hh_repo.get_by_id("not-a-uuid") is None

    # 2. SourceItem repo: boolean param and ILIKE
    si_repo = SqlSourceItemRepository(pg_db)
    si = SourceItem(
        id=str(si_uuid),
        household_id=str(hh_uuid),
        import_batch_id=str(batch_uuid),
        source_type=SourceType.IMAGE,
        original_text="",
        extracted_text="Comprobante No. 123456",
        is_system_message=False,
        line_number=1,
        attachment_name="recibo.webp",
    )
    si_repo.save_all([si])
    insert_si_params = [p for q, p in fake_conn.executed if "INSERT INTO source_items" in q][0]
    assert insert_si_params[12] is False  # Native PostgreSQL BOOLEAN, not int 0
    si_repo.find_by_extracted_substring(str(hh_uuid), "123456")
    assert any("ILIKE %s" in q for q, _ in fake_conn.executed)

    # 3. FinancialEntry repo: Decimal param + LEFT JOIN source_items hydration
    fe_repo = SqlFinancialEntryRepository(pg_db)
    entry = FinancialEntry.create_candidate(
        household_id=str(hh_uuid),
        movement_type=MovementType.EXPENSE,
        amount=Money(Decimal("45000.50"), "COP"),
        transaction_date=TransactionDate("2026-11-23"),
        description="Mercado PG",
        category=Category("Alimentación"),
        source_item_id=str(si_uuid),
    )
    fe_repo.save(entry)
    insert_fe_params = [p for q, p in fake_conn.executed if "INSERT INTO financial_entries" in q][0]
    assert isinstance(insert_fe_params[5], Decimal)

    hydrated_entry = fe_repo.get_by_id(str(hh_uuid), str(entry_uuid))
    assert hydrated_entry is not None
    assert hydrated_entry.amount.amount == Decimal("45000.50")
    assert hydrated_entry.source_reference is not None
    assert hydrated_entry.source_reference.storage_path == f"{hh_uuid}/receipts/recibo.webp"

    # 4. VectorRepository: JSONB metadata, VECTOR(1536) literal, and match_document_chunks(...)
    vec_repo = SqlVectorRepository(pg_db)
    chunk = DocumentChunk(
        id=str(chunk_uuid),
        household_id=str(hh_uuid),
        source_item_id=str(si_uuid),
        content="Pagué 45.000 de mercado en el Éxito",
        metadata={"sender": "Carlos"},
    )
    emb = [0.01] * 1536
    vec_repo.save_embeddings(str(hh_uuid), [chunk], [emb], "gemini-embedding-001", "1")
    assert any("public.document_chunks" in q and "%s::jsonb" in q for q, _ in fake_conn.executed)
    assert any("public.document_embeddings" in q and "%s::vector" in q for q, _ in fake_conn.executed)

    vec_results = vec_repo.search_similar(str(hh_uuid), emb, top_k=3, threshold=0.2)
    assert len(vec_results) == 1
    assert vec_results[0].chunk_id == str(chunk_uuid)
    assert vec_results[0].metadata == {"sender": "Carlos"}
    assert any("public.match_document_chunks" in q for q, _ in fake_conn.executed)

    # 5. TextRetriever: text_search_document_chunks(...)
    text_ret = SqlTextRetriever(pg_db)
    fts_results = text_ret.search_text(str(hh_uuid), "mercado exito", top_k=3)
    assert len(fts_results) == 1
    assert fts_results[0].chunk_id == str(chunk_uuid)
    assert fts_results[0].score == 0.6079
    assert any("public.text_search_document_chunks" in q for q, _ in fake_conn.executed)

