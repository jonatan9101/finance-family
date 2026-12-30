"""Integration tests for SQL repositories extended for Telegram messaging channels, cursors, deduplication and SourceReference hydration."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import (
    HouseholdRole,
    MessagingChannelStatus,
    MessagingProvider,
    MovementType,
    SourceType,
)
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_messaging_sync_cursor_repository import (
    SqlMessagingSyncCursorRepository,
)
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository


def _build_repos():
    db = Database(":memory:")
    db.create_tables()
    return (
        db,
        SqlHouseholdRepository(db),
        SqlMessagingSyncCursorRepository(db),
        SqlImportBatchRepository(db),
        SqlSourceItemRepository(db),
        SqlFinancialEntryRepository(db),
    )


def test_household_repo_persists_roles_messaging_channel_and_atomic_pairing() -> None:
    _, hh_repo, _, _, _, _ = _build_repos()
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

    hh = Household.create(name="Familia Espinosa", creator_user_id="admin-1")
    hh.add_member("member-1", role=HouseholdRole.MEMBER)
    hh.request_messaging_pairing(
        MessagingProvider.TELEGRAM,
        pairing_code_hash="hash-abc",
        expires_at=now + timedelta(minutes=10),
        now=now,
    )
    hh_repo.save(hh)

    # Hydrate by id & by pairing code hash
    by_id = hh_repo.get_by_id(hh.id)
    assert by_id is not None
    assert by_id.is_admin("admin-1") is True
    assert by_id.is_admin("member-1") is False
    assert by_id.get_member_role("member-1") == HouseholdRole.MEMBER

    by_hash = hh_repo.get_by_pairing_code_hash(MessagingProvider.TELEGRAM, "hash-abc")
    assert by_hash is not None
    assert by_hash.id == hh.id

    # Simulate lost-update protection: regenerating code on web invalidates stale poller completion
    web_hh = hh_repo.get_by_id(hh.id)
    assert web_hh is not None
    web_hh.request_messaging_pairing(
        MessagingProvider.TELEGRAM,
        pairing_code_hash="hash-new",
        expires_at=now + timedelta(minutes=10),
        now=now + timedelta(seconds=30),
    )
    hh_repo.save(web_hh)

    by_hash.complete_messaging_pairing(
        MessagingProvider.TELEGRAM,
        external_chat_id="-100777",
        external_chat_title="Familia",
        now=now + timedelta(minutes=1),
    )
    assert (
        hh_repo.complete_messaging_pairing_atomic(by_hash, MessagingProvider.TELEGRAM, "hash-abc")
        is False
    )

    # Atomic completion with the current hash succeeds
    latest = hh_repo.get_by_pairing_code_hash(MessagingProvider.TELEGRAM, "hash-new")
    assert latest is not None
    latest.complete_messaging_pairing(
        MessagingProvider.TELEGRAM,
        external_chat_id="-100777",
        external_chat_title="Familia",
        now=now + timedelta(minutes=1),
    )
    assert (
        hh_repo.complete_messaging_pairing_atomic(latest, MessagingProvider.TELEGRAM, "hash-new")
        is True
    )

    by_chat = hh_repo.get_by_messaging_chat(MessagingProvider.TELEGRAM, "-100777")
    assert by_chat is not None
    assert by_chat.id == hh.id
    channel = by_chat.get_messaging_channel(MessagingProvider.TELEGRAM)
    assert channel is not None
    assert channel.status == MessagingChannelStatus.ACTIVE
    assert channel.pairing_code_hash is None


def test_sync_cursor_repo_monotonic_updates() -> None:
    _, _, cursor_repo, _, _, _ = _build_repos()
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) is None

    cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, 100)
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 100

    # Lower value must never regress the cursor
    cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, 50)
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 100

    cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, 105)
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 105


def test_import_batch_source_item_and_financial_entry_repos() -> None:
    _, hh_repo, _, batch_repo, source_repo, entry_repo = _build_repos()

    hh1 = Household.create(name="Hogar 1", creator_user_id="u1")
    hh2 = Household.create(name="Hogar 2", creator_user_id="u2")
    hh_repo.save(hh1)
    hh_repo.save(hh2)

    batch = ImportBatch.create(hh1.id, SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-28")
    batch.record_streamed_item(succeeded=True)
    batch_repo.save(batch)

    found_batch = batch_repo.get_by_filename(hh1.id, SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-28")
    assert found_batch is not None
    assert found_batch.id == batch.id
    assert batch_repo.get_by_filename(hh2.id, SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-28") is None

    item = SourceItem(
        id="",
        household_id=hh1.id,
        import_batch_id=batch.id,
        source_type=SourceType.TELEGRAM_DOCUMENT,
        original_text="Pago luz cuenta 7880",
        extracted_text="Pago exitoso Comprobante No. 500_123%99 Total pagado: $110.000",
        sender="Maria",
        storage_path=f"{hh1.id}/receipts/luz.pdf",
        external_message_id="telegram:-1001:42",
        media_group_id="album-1",
    )
    source_repo.save(item)

    assert source_repo.find_by_external_message_id(hh1.id, "telegram:-1001:42") is not None
    assert source_repo.find_by_external_message_id(hh2.id, "telegram:-1001:42") is None

    assert source_repo.find_recent_caption_by_media_group(hh1.id, "album-1") == "Pago luz cuenta 7880"
    assert source_repo.find_recent_caption_by_media_group(hh2.id, "album-1") is None

    # Substring lookup covers telegram_document and escapes LIKE wildcards '%' and '_'
    assert source_repo.find_by_extracted_substring(hh1.id, "500_123%99") is not None
    assert source_repo.find_by_extracted_substring(hh1.id, "500X123Y99") is None
    assert source_repo.find_by_extracted_substring(hh2.id, "500_123%99") is None

    # FinancialEntryRepository LEFT JOIN hydrates real source_type and sender
    entry = FinancialEntry.create_candidate(
        household_id=hh1.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(Decimal("110000"), "COP"),
        transaction_date=TransactionDate("2026-12-28"),
        description="Pago luz",
        category=Category("Servicios"),
        source_item_id=item.id,
    )
    entry_repo.save(entry)

    hydrated = entry_repo.get_by_id(hh1.id, entry.id)
    assert hydrated is not None
    assert hydrated.source_reference is not None
    assert hydrated.source_reference.source_type == SourceType.TELEGRAM_DOCUMENT
    assert hydrated.source_reference.sender == "Maria"
    assert hydrated.source_reference.storage_path == f"{hh1.id}/receipts/luz.pdf"
