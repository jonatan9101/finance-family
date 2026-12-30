"""Unit tests for ManageHouseholdMembersUseCase and GetMovementEvidenceUrlUseCase (RBAC, DIP, MIME derivation)."""

from decimal import Decimal
from pathlib import Path
import pytest
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    EvidenceNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.application.use_cases.financial_entries.get_movement_evidence_url import (
    GetMovementEvidenceUrlUseCase,
    derive_mime_type_from_path,
)
from backend.app.application.use_cases.households.manage_household_members_use_case import (
    AddHouseholdMemberCommand,
    ManageHouseholdMembersUseCase,
    RemoveHouseholdMemberCommand,
)
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import HouseholdRole, MovementType, SourceType
from backend.app.domain.shared.exceptions import InvariantViolationException
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter


def test_manage_household_members_enforces_admin_role_and_last_admin_invariant() -> None:
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    hh = Household.create(name="Familia", creator_user_id="admin-1")
    hh_repo.save(hh)

    uc = ManageHouseholdMembersUseCase(hh_repo)

    # Admin can add a standard member
    updated = uc.add_member(
        AddHouseholdMemberCommand(
            household_id=hh.id,
            actor_user_id="admin-1",
            target_user_id="member-1",
            role=HouseholdRole.MEMBER,
        )
    )
    assert updated.is_member("member-1")
    assert updated.is_admin("member-1") is False

    # Standard member cannot add members or self-promote to admin
    with pytest.raises(AdminRoleRequiredException):
        uc.add_member(
            AddHouseholdMemberCommand(
                household_id=hh.id,
                actor_user_id="member-1",
                target_user_id="member-1",
                role=HouseholdRole.ADMIN,
            )
        )

    # Last admin cannot be demoted or removed
    with pytest.raises(InvariantViolationException):
        uc.add_member(
            AddHouseholdMemberCommand(
                household_id=hh.id,
                actor_user_id="admin-1",
                target_user_id="admin-1",
                role=HouseholdRole.MEMBER,
            )
        )
    with pytest.raises(InvariantViolationException):
        uc.remove_member(
            RemoveHouseholdMemberCommand(
                household_id=hh.id,
                actor_user_id="admin-1",
                target_user_id="admin-1",
            )
        )

    # B2: Re-adding an existing ADMIN without passing 'role' (role=None) MUST preserve ADMIN role (no silent demotion)
    uc.add_member(
        AddHouseholdMemberCommand(
            household_id=hh.id,
            actor_user_id="admin-1",
            target_user_id="admin-2",
            role=HouseholdRole.ADMIN,
        )
    )
    preserved = uc.add_member(
        AddHouseholdMemberCommand(
            household_id=hh.id,
            actor_user_id="admin-1",
            target_user_id="admin-2",
        )
    )
    assert preserved.is_admin("admin-2") is True

    # Explicit role=HouseholdRole.MEMBER DOES change role when another admin remains active
    demoted = uc.add_member(
        AddHouseholdMemberCommand(
            household_id=hh.id,
            actor_user_id="admin-1",
            target_user_id="admin-2",
            role=HouseholdRole.MEMBER,
        )
    )
    assert demoted.is_admin("admin-2") is False


def test_get_movement_evidence_url_respects_dip_mime_derivation_and_tenant_isolation(tmp_path: Path) -> None:
    assert derive_mime_type_from_path("hh-1/receipts/foto.JPG") == "image/jpeg"
    assert derive_mime_type_from_path("hh-1/receipts/doc.pdf") == "application/pdf"
    assert derive_mime_type_from_path("hh-1/receipts/img.webp") == "image/webp"
    assert derive_mime_type_from_path("hh-1/receipts/unknown.bin") == "application/octet-stream"

    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)
    local_storage = LocalStorageAdapter(str(tmp_path / "uploads"))

    hh = Household.create(name="Hogar", creator_user_id="u1")
    hh_repo.save(hh)
    batch = ImportBatch.create(hh.id, SourceType.TELEGRAM_IMAGE, "Grupo de Telegram · 2026-12-28")
    batch_repo.save(batch)
    path = local_storage.save_file(hh.id, "comprobante.webp", b"RIFF0000WEBPdata", "image/webp", subfolder="receipts")

    si = SourceItem(
        id="",
        household_id=hh.id,
        import_batch_id=batch.id,
        source_type=SourceType.TELEGRAM_IMAGE,
        original_text="",
        storage_path=path,
    )
    source_repo.save(si)
    entry = FinancialEntry.create_candidate(
        household_id=hh.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(Decimal("35000"), "COP"),
        transaction_date=TransactionDate("2026-12-28"),
        description="Comprobante",
        category=Category("Alimentación"),
        source_item_id=si.id,
    )
    entry_repo.save(entry)

    # Local storage -> supports_direct_signed_urls == False -> returns authenticated /evidence-file path
    uc_local = GetMovementEvidenceUrlUseCase(hh_repo, entry_repo, local_storage)
    dto = uc_local.get_evidence_url(hh.id, entry.id, "u1", expires_in_seconds=999)
    assert dto.url == f"/api/households/{hh.id}/movements/{entry.id}/evidence-file"
    assert dto.expires_in_seconds == 300
    assert dto.mime_type == "image/webp"

    file_dto = uc_local.get_evidence_file(hh.id, entry.id, "u1")
    assert file_dto.content == b"RIFF0000WEBPdata"
    assert file_dto.mime_type == "image/webp"

    # Outsider blocked with UnauthorizedHouseholdAccessException
    with pytest.raises(UnauthorizedHouseholdAccessException):
        uc_local.get_evidence_url(hh.id, entry.id, "intruder")

    # Fake cloud storage with supports_direct_signed_urls == True -> returns direct signed URL via DIP
    class _FakeSignedStorage:
        @property
        def supports_direct_signed_urls(self) -> bool:
            return True

        def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
            return f"https://storage.local/sign/{storage_path}?ttl={expires_in_seconds}"

    uc_cloud = GetMovementEvidenceUrlUseCase(hh_repo, entry_repo, _FakeSignedStorage())  # type: ignore[arg-type]
    dto_cloud = uc_cloud.get_evidence_url(hh.id, entry.id, "u1", expires_in_seconds=180)
    assert dto_cloud.url.startswith("https://storage.local/sign/")
    assert "ttl=180" in dto_cloud.url

    # B4: Direct server-side file streaming (/evidence-file) is disabled when direct signed URLs are supported
    with pytest.raises(EvidenceNotFoundException):
        uc_cloud.get_evidence_file(hh.id, entry.id, "u1")

    # Movement without attachment raises EvidenceNotFoundException
    entry_no_file = FinancialEntry.create_candidate(
        household_id=hh.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(Decimal("12000"), "COP"),
        transaction_date=TransactionDate("2026-12-28"),
        description="Texto sin archivo",
        category=Category("Transporte"),
    )
    entry_repo.save(entry_no_file)
    with pytest.raises(EvidenceNotFoundException):
        uc_local.get_evidence_url(hh.id, entry_no_file.id, "u1")


def test_query_router_word_boundaries_evidence_nosniff_and_llm_exponential_backoff(
    tmp_path: Path,
) -> None:
    import io
    import httpx
    from backend.app.application.use_cases.questions.query_router import QueryRouter, QueryType
    from backend.app.bootstrap import build_container, set_container
    from backend.app.infrastructure.ai.llm.external_llm import ExternalLLMAdapter
    from backend.app.main import app
    from backend.tests.asgi_client import DirectAsgiClient
    from backend.tests.async_helper import run_sync

    # B3: 'chatarrería' must NOT trigger 'chat' RAG signal
    router = QueryRouter()
    assert run_sync(router.route("¿Cuánto gasté en la chatarrería?")) == QueryType.SQL
    assert run_sync(router.route("¿Qué se dijo en el chat del grupo de Telegram?")) == QueryType.RAG
    assert run_sync(router.route("¿Cuánto gastamos en total y qué acordaron en Telegram?")) == QueryType.HYBRID

    # B4: HTTP GET .../evidence-file emits X-Content-Type-Options: nosniff
    container = build_container(
        db_path=str(tmp_path / "b4_api.db"),
        storage_dir=str(tmp_path / "uploads_b4"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)
    hdr = {"X-User-Id": "admin-b4"}
    hh_id = client.post(
        "/api/households",
        json={"name": "Hogar Nosniff", "default_currency": "COP"},
        headers=hdr,
    ).json()["id"]
    imp = client.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("recibo.png", io.BytesIO(b"\x89PNG\r\n\x1a\nSIMULATED_PNG_RECEIPT_HEADER_TOTAL_50000"), "image/png")},
        headers=hdr,
    ).json()
    ev_res = client.get(
        f"/api/households/{hh_id}/movements/{imp['candidate_id']}/evidence-file",
        headers=hdr,
    )
    assert ev_res.status_code == 200
    assert ev_res.headers.get("x-content-type-options") == "nosniff"
    assert ev_res.headers.get("cache-control") == "no-store"

    # Missing physical file on disk while storage_path exists in DB returns controlled 404 (never 500)
    for stored_file in (tmp_path / "uploads_b4").rglob("*"):
        if stored_file.is_file():
            stored_file.unlink()
    ev_missing = client.get(
        f"/api/households/{hh_id}/movements/{imp['candidate_id']}/evidence-file",
        headers=hdr,
    )
    assert ev_missing.status_code == 404

    # B6: ExternalLLMAdapter uses exponential backoff with jitter on 429/503
    sleeps: list[float] = []
    calls = {"n": 0}

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            return httpx.Response(429, json={"error": "rate limit"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def _run_llm():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            adapter = ExternalLLMAdapter(
                api_key="test-key",
                max_retries=2,
                base_backoff_seconds=1.0,
                client=http_client,
                sleep_fn=fake_sleep,
            )
            return await adapter.generate("hola")

    resp = run_sync(_run_llm())
    assert resp.content == "ok"
    assert len(sleeps) == 2
    assert 1.0 <= sleeps[0] <= 1.25
    assert 2.0 <= sleeps[1] <= 2.25
