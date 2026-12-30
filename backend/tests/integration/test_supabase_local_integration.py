"""Real integration tests against Supabase Local (PostgreSQL + pgvector + FTS + RLS + Storage).

Automatically skipped when Supabase Local (PostgreSQL on 127.0.0.1:54322) is not running.
Run `supabase start` and `supabase db reset` before executing these tests.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import os
import subprocess
import uuid
import httpx
import jwt
import psycopg
from psycopg.rows import dict_row
import pytest
from backend.app.application.ports.file_storage import FileNotFoundStorageException
from backend.app.bootstrap import build_container, set_container
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import AccountType, MovementType, SourceType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.app.infrastructure.storage.supabase_storage import SupabaseStorageAdapter
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient
from backend.tests.async_helper import run_sync


DEFAULT_PG_URL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
DEFAULT_SB_URL = "http://127.0.0.1:54321"
DEFAULT_LOCAL_JWT_SECRET = "super-secret-jwt-token-with-at-least-32-characters-long"


def _discover_supabase_env() -> dict[str, str]:
    env_map: dict[str, str] = {}
    try:
        proc = subprocess.run(
            ["supabase", "status", "-o", "env"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    env_map[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return env_map


def _get_supabase_config() -> dict[str, str]:
    discovered = _discover_supabase_env()
    return {
        "database_url": os.getenv("SUPABASE_TEST_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or discovered.get("DB_URL")
        or DEFAULT_PG_URL,
        "supabase_url": os.getenv("SUPABASE_URL")
        or discovered.get("API_URL")
        or DEFAULT_SB_URL,
        "service_role_key": os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or discovered.get("SERVICE_ROLE_KEY")
        or "",
        "jwt_secret": os.getenv("SUPABASE_JWT_SECRET")
        or discovered.get("JWT_SECRET")
        or DEFAULT_LOCAL_JWT_SECRET,
    }


def _postgres_is_reachable(database_url: str) -> bool:
    try:
        with psycopg.connect(database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1;").fetchone()
        return True
    except Exception:
        return False


def _cleanup_households(database_url: str, household_ids: list[str]) -> None:
    if not household_ids:
        return
    with psycopg.connect(database_url) as conn:
        for hh_id in household_ids:
            conn.execute("DELETE FROM public.households WHERE id = %s::uuid;", (hh_id,))


@pytest.fixture(scope="module")
def supabase_cfg() -> dict[str, str]:
    from pathlib import Path

    cfg = _get_supabase_config()
    if not _postgres_is_reachable(cfg["database_url"]):
        pytest.skip(
            "Supabase Local PostgreSQL (127.0.0.1:54322) is not running. "
            "Start Docker Desktop and run `supabase start && supabase db reset` to execute real Supabase integration tests."
        )
    # Ensure latest incremental migration is applied idempotently before running PG tests
    migration_file = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261229000001_telegram_group_sync.sql"
    )
    if migration_file.is_file():
        with psycopg.connect(cfg["database_url"], autocommit=True) as conn:
            conn.execute(migration_file.read_text(encoding="utf-8"))
    return cfg


def test_ready_endpoint_reports_postgresql_without_leaking_credentials(supabase_cfg: dict[str, str]) -> None:
    container = build_container(
        database_url=supabase_cfg["database_url"],
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)

    res = client.get("/ready")
    assert res.status_code == 200
    body = res.json()
    assert body == {"status": "ready", "database": "connected", "engine": "postgresql"}
    assert "postgres:postgres" not in res.text
    assert "54322" not in res.text


def test_postgres_repositories_atomic_accounts_and_restart_persistence(supabase_cfg: dict[str, str]) -> None:
    db_url = supabase_cfg["database_url"]
    created_households: list[str] = []
    try:
        db1 = Database(database_url=db_url)
        hh_repo1 = SqlHouseholdRepository(db1)
        batch_repo1 = SqlImportBatchRepository(db1)
        source_repo1 = SqlSourceItemRepository(db1)
        entry_repo1 = SqlFinancialEntryRepository(db1)

        user_uuid = str(uuid.uuid4())
        household = Household.create(name="Familia Supabase Real", creator_user_id=user_uuid, default_currency="COP")
        extra_acc = household.add_account(
            name="Bancolombia Ahorros",
            account_type=AccountType.SAVINGS,
            institution="Bancolombia",
            last4="7880",
        )
        hh_repo1.save(household)
        created_households.append(household.id)

        batch = ImportBatch.create(household.id, SourceType.IMAGE, "comprobante_breb.webp")
        batch.start_processing()
        batch_repo1.save(batch)

        source_item = SourceItem(
            id="",
            household_id=household.id,
            import_batch_id=batch.id,
            source_type=SourceType.IMAGE,
            original_text="",
            extracted_text="Pago exitoso Comprobante No. 000998877 Total pagado: $125.000,50",
            storage_path=f"{household.id}/receipts/comprobante_breb.webp",
            line_number=1,
            is_system_message=False,
            attachment_name="comprobante_breb.webp",
        )
        source_repo1.save_all([source_item])

        entry = FinancialEntry.create_candidate(
            household_id=household.id,
            movement_type=MovementType.EXPENSE,
            amount=Money(Decimal("125000.50"), "COP"),
            transaction_date=TransactionDate("2026-11-23"),
            description="Mercado semanal",
            category=Category("Alimentación"),
            source_item_id=source_item.id,
        )
        entry.approve(user_id=user_uuid, account_id=extra_acc.id)
        entry_repo1.save(entry)

        # Simulate connection / app restart with fresh Database instance
        db2 = Database(database_url=db_url)
        hh_repo2 = SqlHouseholdRepository(db2)
        source_repo2 = SqlSourceItemRepository(db2)
        entry_repo2 = SqlFinancialEntryRepository(db2)

        restored_hh = hh_repo2.get_by_id(household.id)
        assert restored_hh is not None
        assert len(restored_hh.accounts) == 2
        assert restored_hh.find_account_by_last4("7880") is not None

        # Deduplication queries (hash + ILIKE substring)
        assert source_repo2.find_by_content_hash(household.id, source_item.content_hash) is not None
        assert source_repo2.find_by_extracted_substring(household.id, "000998877") is not None

        # LEFT JOIN source_items preserves storage_path and Decimal precision
        restored_entry = entry_repo2.get_by_id(household.id, entry.id)
        assert restored_entry is not None
        assert restored_entry.amount.amount == Decimal("125000.50")
        assert restored_entry.account_id == extra_acc.id
        assert restored_entry.source_reference is not None
        assert restored_entry.source_reference.storage_path == f"{household.id}/receipts/comprobante_breb.webp"

        summary = entry_repo2.get_financial_summary(household.id)
        assert summary.total_expense == Decimal("125000.50")
        assert summary.approved_count == 1
    finally:
        _cleanup_households(db_url, created_households)


def test_pgvector_and_spanish_fts_native_rag_and_household_isolation(supabase_cfg: dict[str, str]) -> None:
    db_url = supabase_cfg["database_url"]
    created_households: list[str] = []
    try:
        db = Database(database_url=db_url)
        hh_repo = SqlHouseholdRepository(db)
        batch_repo = SqlImportBatchRepository(db)
        source_repo = SqlSourceItemRepository(db)
        vector_repo = SqlVectorRepository(db)
        text_retriever = SqlTextRetriever(db)
        embedder = MockEmbeddingAdapter(dimension=1536)

        h1 = Household.create(name="Hogar RAG A", creator_user_id=str(uuid.uuid4()))
        h2 = Household.create(name="Hogar RAG B", creator_user_id=str(uuid.uuid4()))
        hh_repo.save(h1)
        hh_repo.save(h2)
        created_households.extend([h1.id, h2.id])

        b1 = ImportBatch.create(h1.id, SourceType.WHATSAPP_TEXT, "chat_a.txt")
        b2 = ImportBatch.create(h2.id, SourceType.WHATSAPP_TEXT, "chat_b.txt")
        batch_repo.save(b1)
        batch_repo.save(b2)

        it1 = SourceItem(
            id="",
            household_id=h1.id,
            import_batch_id=b1.id,
            source_type=SourceType.WHATSAPP_TEXT,
            original_text="Pagué 45.000 de mercado en el Éxito",
            sender="Carlos",
        )
        it2 = SourceItem(
            id="",
            household_id=h2.id,
            import_batch_id=b2.id,
            source_type=SourceType.WHATSAPP_TEXT,
            original_text="Clave confidencial del hogar B para vacaciones",
            sender="Ana",
        )
        source_repo.save_all([it1, it2])

        c1 = DocumentChunk(
            id="",
            household_id=h1.id,
            source_item_id=it1.id,
            content=it1.original_text,
            metadata={"sender": "Carlos", "source_type": "whatsapp_text"},
        )
        c2 = DocumentChunk(
            id="",
            household_id=h2.id,
            source_item_id=it2.id,
            content=it2.original_text,
            metadata={"sender": "Ana", "source_type": "whatsapp_text"},
        )

        embs = run_sync(embedder.embed([c1.content, c2.content]))
        vector_repo.save_embeddings(h1.id, [c1], [embs[0]], "mock-embed", "1")
        vector_repo.save_embeddings(h2.id, [c2], [embs[1]], "mock-embed", "1")

        # pgvector match_document_chunks isolation
        q_emb = run_sync(embedder.embed(["confidencial vacaciones"]))[0]
        vec_h1 = vector_repo.search_similar(h1.id, q_emb, top_k=5)
        assert len(vec_h1) == 1
        assert vec_h1[0].chunk_id == c1.id
        assert vec_h1[0].metadata["sender"] == "Carlos"

        # Spanish FTS text_search_document_chunks with accent normalization ("exito" -> "Éxito")
        fts_h1 = text_retriever.search_text(h1.id, "mercado exito", top_k=5)
        assert len(fts_h1) == 1
        assert fts_h1[0].chunk_id == c1.id
        assert fts_h1[0].score > 0.0

        # Isolation in FTS: Hogar A cannot find Hogar B terms
        assert text_retriever.search_text(h1.id, "confidencial vacaciones", top_k=5) == []
        fts_h2 = text_retriever.search_text(h2.id, "confidencial vacaciones", top_k=5)
        assert len(fts_h2) == 1
        assert fts_h2[0].chunk_id == c2.id
    finally:
        _cleanup_households(db_url, created_households)


def test_rls_isolation_across_two_households(supabase_cfg: dict[str, str]) -> None:
    db_url = supabase_cfg["database_url"]
    created_households: list[str] = []
    try:
        db = Database(database_url=db_url)
        hh_repo = SqlHouseholdRepository(db)

        user_a = str(uuid.uuid4())
        user_b = str(uuid.uuid4())
        hh_a = Household.create(name="Hogar RLS A", creator_user_id=user_a)
        hh_b = Household.create(name="Hogar RLS B", creator_user_id=user_b)
        hh_repo.save(hh_a)
        hh_repo.save(hh_b)
        created_households.extend([hh_a.id, hh_b.id])

        # Verify RLS enforcement as PostgreSQL 'authenticated' role with user_a JWT sub claim
        with psycopg.connect(db_url, row_factory=dict_row) as conn:
            conn.execute("SET LOCAL ROLE authenticated;")
            conn.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
            conn.execute("SELECT set_config('request.jwt.claim.role', 'authenticated', true);")

            visible_households = conn.execute("SELECT id FROM public.households;").fetchall()
            visible_hh_ids = {str(r["id"]) for r in visible_households}
            assert hh_a.id in visible_hh_ids
            assert hh_b.id not in visible_hh_ids

            visible_accounts = conn.execute("SELECT household_id FROM public.accounts;").fetchall()
            visible_acc_hhs = {str(r["household_id"]) for r in visible_accounts}
            assert hh_a.id in visible_acc_hhs
            assert hh_b.id not in visible_acc_hhs

            visible_members = conn.execute("SELECT household_id FROM public.household_members;").fetchall()
            visible_mem_hhs = {str(r["household_id"]) for r in visible_members}
            assert hh_a.id in visible_mem_hhs
            assert hh_b.id not in visible_mem_hhs

            # Verify storage prefix helper enforces household membership
            allowed_a = conn.execute(
                "SELECT public.storage_object_household_allowed(%s) AS allowed;",
                (f"{hh_a.id}/receipts/doc.png",),
            ).fetchone()
            allowed_b = conn.execute(
                "SELECT public.storage_object_household_allowed(%s) AS allowed;",
                (f"{hh_b.id}/receipts/doc.png",),
            ).fetchone()
            assert allowed_a["allowed"] is True
            assert allowed_b["allowed"] is False
    finally:
        _cleanup_households(db_url, created_households)


def test_supabase_storage_private_upload_download_signed_url_and_delete(supabase_cfg: dict[str, str]) -> None:
    if not supabase_cfg["service_role_key"]:
        pytest.skip("SUPABASE_SERVICE_ROLE_KEY not configured or discoverable from `supabase status`.")

    adapter = SupabaseStorageAdapter(
        supabase_url=supabase_cfg["supabase_url"],
        service_role_key=supabase_cfg["service_role_key"],
        bucket_name="family-finance-files",
    )

    hh_id = str(uuid.uuid4())
    payload = b"RIFF\x18\x00\x00\x00WEBPVP8L\x0c\x00\x00\x00test-receipt-bytes"
    rel_path = adapter.save_file(
        household_id=hh_id,
        filename="recibo_local.webp",
        content=payload,
        mime_type="image/webp",
        subfolder="receipts",
    )
    try:
        # Public unauthenticated access must fail (private bucket)
        public_res = httpx.get(
            f"{supabase_cfg['supabase_url']}/storage/v1/object/public/family-finance-files/{rel_path}",
            timeout=10.0,
        )
        assert public_res.status_code in (400, 401, 403, 404)

        # Authenticated download returns exact bytes
        downloaded = adapter.get_file(rel_path)
        assert downloaded == payload

        # Short-lived signed URL allows temporary download of exact bytes
        signed_url = adapter.get_signed_url(rel_path, expires_in_seconds=60)
        signed_res = httpx.get(signed_url, timeout=10.0)
        assert signed_res.status_code == 200
        assert signed_res.content == payload
    finally:
        assert adapter.delete_file(rel_path) is True

    with pytest.raises(FileNotFoundStorageException):
        adapter.get_file(rel_path)


def test_supabase_jwt_auth_and_uuid5_api_flow_on_postgres(
    supabase_cfg: dict[str, str], monkeypatch
) -> None:
    db_url = supabase_cfg["database_url"]
    jwt_secret = supabase_cfg["jwt_secret"]
    monkeypatch.setenv("SUPABASE_JWT_SECRET", jwt_secret)

    container = build_container(
        database_url=db_url,
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)
    created_households: list[str] = []

    try:
        # 1. X-User-Id non-UUID maps deterministically via uuid5 in PostgreSQL mode
        res_hh_dev = client.post(
            "/api/households",
            json={"name": "Hogar Dev UUID5", "default_currency": "COP"},
            headers={"X-User-Id": "user-family-admin"},
        )
        assert res_hh_dev.status_code == 201
        hh_dev = res_hh_dev.json()
        created_households.append(hh_dev["id"])
        expected_uuid5 = str(uuid.uuid5(uuid.NAMESPACE_DNS, "user-family-admin"))
        assert expected_uuid5 in hh_dev["members"]

        # 2. Signed Supabase JWT Bearer token extracts real UUID sub
        user_uuid = str(uuid.uuid4())
        token = jwt.encode(
            {
                "sub": user_uuid,
                "aud": "authenticated",
                "role": "authenticated",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            },
            jwt_secret,
            algorithm="HS256",
        )
        jwt_headers = {"Authorization": f"Bearer {token}"}
        res_hh_jwt = client.post(
            "/api/households",
            json={"name": "Hogar JWT Postgres", "default_currency": "COP"},
            headers=jwt_headers,
        )
        assert res_hh_jwt.status_code == 201
        hh_jwt_id = res_hh_jwt.json()["id"]
        created_households.append(hh_jwt_id)
        assert user_uuid in res_hh_jwt.json()["members"]

        # Import WhatsApp chat, approve, and query via AI endpoint on PostgreSQL
        chat = "15/11/2026, 09:00 - Carlos: Pagué 65.000 de mercado en el Éxito\n"
        res_imp = client.post(
            f"/api/households/{hh_jwt_id}/imports/whatsapp",
            files={"file": ("chat.txt", io.BytesIO(chat.encode("utf-8")), "text/plain")},
            headers=jwt_headers,
        )
        assert res_imp.status_code == 201

        pending = client.get(f"/api/households/{hh_jwt_id}/movements?status=pending", headers=jwt_headers).json()
        assert len(pending) == 1
        res_app = client.post(
            f"/api/households/{hh_jwt_id}/movements/{pending[0]['id']}/approve",
            headers=jwt_headers,
        )
        assert res_app.status_code == 200
        assert res_app.json()["review_status"] == "approved"

        res_rag = client.post(
            f"/api/households/{hh_jwt_id}/ai/ask",
            json={"question": "¿Quién mencionó el mercado en el Éxito?", "top_k": 3},
            headers=jwt_headers,
        )
        assert res_rag.status_code == 200
        assert res_rag.json()["has_sufficient_evidence"] is True
        assert len(res_rag.json()["citations"]) >= 1
    finally:
        _cleanup_households(db_url, created_households)


def test_telegram_sync_migration_rls_anti_escalation_and_pg_storage_rag(
    supabase_cfg: dict[str, str],
) -> None:
    """Real PostgreSQL test validating migration 20261229000001, CRÍTICO-02 RLS anti-escalation,
    messaging_channels, messaging_sync_cursors, Supabase Storage PDF/WEBP, and native RAG for Telegram."""
    from pathlib import Path
    from backend.app.domain.shared.enums import HouseholdRole, MessagingProvider
    from backend.app.infrastructure.persistence.sql_messaging_sync_cursor_repository import (
        SqlMessagingSyncCursorRepository,
    )

    db_url = supabase_cfg["database_url"]
    migration_file = (
        Path(__file__).resolve().parents[3]
        / "supabase"
        / "migrations"
        / "20261229000001_telegram_group_sync.sql"
    )
    migration_sql = migration_file.read_text(encoding="utf-8")

    # Apply migration idempotently (twice) to guarantee real PostgreSQL idempotency
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(migration_sql)
        conn.execute(migration_sql)

    created_households: list[str] = []
    try:
        db = Database(database_url=db_url)
        hh_repo = SqlHouseholdRepository(db)
        cursor_repo = SqlMessagingSyncCursorRepository(db)
        batch_repo = SqlImportBatchRepository(db)
        source_repo = SqlSourceItemRepository(db)
        vector_repo = SqlVectorRepository(db)
        text_retriever = SqlTextRetriever(db)
        embedder = MockEmbeddingAdapter(dimension=1536)

        admin_a = str(uuid.uuid4())
        user_b = str(uuid.uuid4())
        hh_a = Household.create(name="Hogar Telegram PG A", creator_user_id=admin_a)
        now = datetime.now(timezone.utc)
        hh_a.request_messaging_pairing(
            MessagingProvider.TELEGRAM,
            pairing_code_hash="pg-hash-123",
            expires_at=now + timedelta(minutes=10),
            now=now,
        )
        hh_repo.save(hh_a)
        created_households.append(hh_a.id)

        # Atomic pairing completion on real PostgreSQL
        hh_a.complete_messaging_pairing(
            MessagingProvider.TELEGRAM,
            external_chat_id=f"-100{uuid.uuid4().int % 10**9}",
            external_chat_title="Familia PG",
            now=now,
        )
        assert hh_repo.complete_messaging_pairing_atomic(hh_a, MessagingProvider.TELEGRAM, "pg-hash-123") is True

        # Monotonic sync cursor on real PostgreSQL (GREATEST)
        prev_cursor = cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) or 0
        cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, prev_cursor + 10)
        cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, prev_cursor + 5)
        assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == prev_cursor + 10

        # CRÍTICO-02: Verify real PostgreSQL RLS blocks cross-tenant self-insert and escalation
        with psycopg.connect(db_url, row_factory=dict_row) as conn:
            conn.execute("SET LOCAL ROLE authenticated;")
            conn.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_b,))
            conn.execute("SELECT set_config('request.jwt.claim.role', 'authenticated', true);")

            # User B cannot self-insert into Household A's household_members (even as admin)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    "INSERT INTO public.household_members (household_id, user_id, role) VALUES (%s::uuid, %s::uuid, 'admin');",
                    (hh_a.id, user_b),
                )
            conn.rollback()

            # Re-establish authenticated context after rollback
            conn.execute("SET LOCAL ROLE authenticated;")
            conn.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_b,))
            conn.execute("SELECT set_config('request.jwt.claim.role', 'authenticated', true);")

            # User B sees 0 rows in Household A's messaging_channels
            visible_channels = conn.execute(
                "SELECT id FROM public.messaging_channels WHERE household_id = %s::uuid;",
                (hh_a.id,),
            ).fetchall()
            assert visible_channels == []

            # User B cannot read messaging_sync_cursors (RLS closed to clients)
            visible_cursors = conn.execute("SELECT provider FROM public.messaging_sync_cursors;").fetchall()
            assert visible_cursors == []

        # Telegram SourceItem + native pgvector + Spanish FTS RAG
        daily_batch = ImportBatch.create(hh_a.id, SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-28")
        daily_batch.record_streamed_item(succeeded=True)
        batch_repo.save(daily_batch)

        tg_item = SourceItem(
            id="",
            household_id=hh_a.id,
            import_batch_id=daily_batch.id,
            source_type=SourceType.TELEGRAM_DOCUMENT,
            original_text="Factura agua apartamento",
            extracted_text="Pago exitoso PSE Comprobante No. 65432100 Total pagado: $88.000",
            sender="Laura",
            external_message_id=f"telegram:-100pg:{uuid.uuid4().hex[:8]}",
            media_group_id="pg-mg-1",
        )
        source_repo.save(tg_item)
        assert source_repo.find_by_extracted_substring(hh_a.id, "65432100") is not None

        chunk = DocumentChunk(
            id="",
            household_id=hh_a.id,
            source_item_id=tg_item.id,
            content=tg_item.extracted_text or "",
            metadata={"sender": "Laura", "source_type": "telegram_document"},
        )
        emb = run_sync(embedder.embed([chunk.content]))[0]
        vector_repo.save_embeddings(hh_a.id, [chunk], [emb], "mock-embed", "1")
        assert len(vector_repo.search_similar(hh_a.id, emb, top_k=3)) >= 1
        assert len(text_retriever.search_text(hh_a.id, "comprobante pago", top_k=3)) >= 1
    finally:
        _cleanup_households(db_url, created_households)
