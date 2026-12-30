"""Integration tests for Telegram Channels API, Evidence URL/File endpoints, Members RBAC, and TelegramPollingWorker."""

from datetime import datetime, timezone
from pathlib import Path
import pytest
from backend.app.application.ports.messaging_gateway import (
    IncomingMessagingUpdate,
    TransientMessagingError,
)
from backend.app.bootstrap import build_container, set_container
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient
from backend.tests.async_helper import run_sync


def _make_update(**kwargs) -> IncomingMessagingUpdate:
    defaults = dict(
        update_id=1,
        provider=MessagingProvider.TELEGRAM,
        chat_id="-100888",
        chat_type="supergroup",
        chat_title="Familia API",
        message_id=1,
        sender_name="Laura",
        sent_at=datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc),
    )
    defaults.update(kwargs)
    return IncomingMessagingUpdate(**defaults)


def test_channels_api_rbac_members_and_evidence_endpoints(tmp_path: Path) -> None:
    container = build_container(
        db_path=str(tmp_path / "channels_api.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)

    admin_hdr = {"X-User-Id": "admin-user"}
    member_hdr = {"X-User-Id": "member-user"}
    outsider_hdr = {"X-User-Id": "outsider-user"}

    # 1. Create household -> creator gets current_user_role="admin"
    res_hh = client.post(
        "/api/households",
        json={"name": "Familia API", "default_currency": "COP"},
        headers=admin_hdr,
    )
    assert res_hh.status_code == 201
    hh = res_hh.json()
    hh_id = hh["id"]
    assert hh["current_user_role"] == "admin"

    # 2. Admin adds member; member sees current_user_role="member" and gets 403 on POST /members
    res_add = client.post(
        f"/api/households/{hh_id}/members",
        json={"user_id": "member-user", "role": "member"},
        headers=admin_hdr,
    )
    assert res_add.status_code == 200
    assert "member-user" in res_add.json()["members"]

    res_get_member = client.get(f"/api/households/{hh_id}", headers=member_hdr)
    assert res_get_member.status_code == 200
    assert res_get_member.json()["current_user_role"] == "member"

    # Member attempting self-promotion to admin -> 403
    res_promote = client.post(
        f"/api/households/{hh_id}/members",
        json={"user_id": "member-user", "role": "admin"},
        headers=member_hdr,
    )
    assert res_promote.status_code == 403

    # Last admin attempting to demote self -> 400
    res_demote = client.post(
        f"/api/households/{hh_id}/members",
        json={"user_id": "admin-user", "role": "member"},
        headers=admin_hdr,
    )
    assert res_demote.status_code == 400

    # 3. Channels API RBAC: member can GET status (can_manage=False), gets 403 on all mutations
    res_st_mem = client.get(f"/api/households/{hh_id}/channels/telegram", headers=member_hdr)
    assert res_st_mem.status_code == 200
    assert res_st_mem.json()["status"] == "disconnected"
    assert res_st_mem.json()["status_label"] == "Desconectado"
    assert res_st_mem.json()["can_manage"] is False

    assert client.post(f"/api/households/{hh_id}/channels/telegram/pairing-code", headers=member_hdr).status_code == 403
    assert client.post(f"/api/households/{hh_id}/channels/telegram/pause", headers=member_hdr).status_code == 403
    assert client.post(f"/api/households/{hh_id}/channels/telegram/resume", headers=member_hdr).status_code == 403
    assert client.delete(f"/api/households/{hh_id}/channels/telegram", headers=member_hdr).status_code == 403

    # Outsider gets 403 on GET
    assert client.get(f"/api/households/{hh_id}/channels/telegram", headers=outsider_hdr).status_code == 403

    # 4. Admin generates pairing code (201); GET never re-exposes code or hash
    res_pair = client.post(f"/api/households/{hh_id}/channels/telegram/pairing-code", headers=admin_hdr)
    assert res_pair.status_code == 201
    pair_body = res_pair.json()
    assert pair_body["code"].startswith("FAM-")
    assert pair_body["command"] == f"/vincular {pair_body['code']}"
    assert pair_body["expires_in_seconds"] == 600

    res_st_pending = client.get(f"/api/households/{hh_id}/channels/telegram", headers=admin_hdr)
    assert res_st_pending.status_code == 200
    assert pair_body["code"] not in res_st_pending.text
    assert "pairing_code_hash" not in res_st_pending.text

    # 5. Poller processes /vincular + receipt photo with caption
    gw = container.messaging_update_source
    assert isinstance(gw, MockMessagingGateway)
    jpeg_bytes = b"\xff\xd8\xff\xe0test-telegram-receipt-bytes"
    gw.register_file("tg_receipt_1", jpeg_bytes, "comprobante_tg.jpg")
    gw.enqueue_updates(
        [
            _make_update(update_id=50, message_id=10, text=pair_body["command"]),
            _make_update(
                update_id=51,
                message_id=11,
                attachment_file_id="tg_receipt_1",
                attachment_mime_type="image/jpeg",
                attachment_file_name="comprobante_tg.jpg",
                caption="Pagué 55.000 de mercado en D1",
            ),
        ]
    )
    processed = run_sync(container.telegram_polling_worker.poll_once())
    assert processed == 2
    assert container.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 51

    # Generating pairing code while active -> 409 Conflict
    assert client.post(f"/api/households/{hh_id}/channels/telegram/pairing-code", headers=admin_hdr).status_code == 409

    # Pause -> Resume -> Unlink
    res_pause = client.post(f"/api/households/{hh_id}/channels/telegram/pause", headers=admin_hdr)
    assert res_pause.status_code == 200 and res_pause.json()["status"] == "paused"
    res_resume = client.post(f"/api/households/{hh_id}/channels/telegram/resume", headers=admin_hdr)
    assert res_resume.status_code == 200 and res_resume.json()["status"] == "active"

    # 6. Movements API exposes real source_type="telegram_image", sender="Laura", has_evidence_file=True
    res_movs = client.get(f"/api/households/{hh_id}/movements?status=pending", headers=member_hdr)
    assert res_movs.status_code == 200
    movs = res_movs.json()
    assert len(movs) == 1
    mov = movs[0]
    assert mov["source_type"] == "telegram_image"
    assert mov["sender"] == "Laura"
    assert mov["has_evidence_file"] is True

    # 7. Evidence URL and Evidence File endpoints (Cache-Control: no-store, auth enforced)
    res_ev_url = client.get(f"/api/households/{hh_id}/movements/{mov['id']}/evidence-url", headers=member_hdr)
    assert res_ev_url.status_code == 200
    assert res_ev_url.headers.get("cache-control") == "no-store"
    ev_body = res_ev_url.json()
    assert ev_body["url"] == f"/api/households/{hh_id}/movements/{mov['id']}/evidence-file"
    assert ev_body["expires_in_seconds"] <= 300
    assert ev_body["mime_type"] == "image/jpeg"

    res_ev_file = client.get(ev_body["url"], headers=member_hdr)
    assert res_ev_file.status_code == 200
    assert res_ev_file.headers.get("cache-control") == "no-store"
    assert res_ev_file.content == jpeg_bytes

    # Outsider blocked from evidence-url and evidence-file
    assert client.get(f"/api/households/{hh_id}/movements/{mov['id']}/evidence-url", headers=outsider_hdr).status_code == 403
    assert client.get(ev_body["url"], headers=outsider_hdr).status_code == 403

    # Unlink -> 200; second unlink -> 400
    assert client.delete(f"/api/households/{hh_id}/channels/telegram", headers=admin_hdr).status_code == 200
    assert client.delete(f"/api/households/{hh_id}/channels/telegram", headers=admin_hdr).status_code == 400


def test_polling_worker_zero_off_by_one_poison_pill_transient_and_empty_cycles(tmp_path: Path) -> None:
    container = build_container(
        db_path=str(tmp_path / "worker_test.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    gw = container.messaging_update_source
    assert isinstance(gw, MockMessagingGateway)
    worker = container.telegram_polling_worker

    # 1. Empty cycle does zero extra DB reads after initial cursor lookup
    assert run_sync(worker.poll_once()) == 0
    cursor_calls = {"reads": 0}
    orig_get = container.cursor_repo.get_last_update_id

    def counting_get(provider):
        cursor_calls["reads"] += 1
        return orig_get(provider)

    container.cursor_repo.get_last_update_id = counting_get  # type: ignore[assignment]
    assert run_sync(worker.poll_once()) == 0
    assert cursor_calls["reads"] == 0

    # 2. Link a household so updates are actually ingested
    from backend.app.domain.household.household import Household

    hh = Household.create(name="Hogar Poller", creator_user_id="admin-1")
    container.household_repo.save(hh)
    code = container.manage_telegram_channel_uc.generate_pairing_code(hh.id, "admin-1").code
    gw.enqueue_update(_make_update(update_id=99, message_id=99, text=f"/vincular {code}"))
    assert run_sync(worker.poll_once()) == 1
    assert container.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 99

    # 3. Poison pill at update_id=100 (raises ValueError inside ingest) -> saves last_update_id=100 (NOT 101)
    # Next poll requests offset=101 and processes update_id=101 cleanly (anti-off-by-one!)
    orig_ingest = worker.ingest_message_uc.execute

    async def flaky_ingest(update, *, shared_caption=None):
        if update.update_id == 100:
            raise ValueError("Simulated corrupt payload poison pill")
        return await orig_ingest(update, shared_caption=shared_caption)

    worker.ingest_message_uc.execute = flaky_ingest  # type: ignore[assignment]
    gw.enqueue_update(_make_update(update_id=100, message_id=100, text="Pagué 10.000 veneno"))
    assert run_sync(worker.poll_once()) == 1
    assert container.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 100

    gw.enqueue_update(_make_update(update_id=101, message_id=101, text="Pagué 25.000 de taxi hoy"))
    assert run_sync(worker.poll_once()) == 1
    assert gw.get_updates_calls[-1] == 101
    assert container.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 101
    entries = container.financial_entry_repo.list_entries(hh.id)
    assert len(entries) == 1

    # 4. Transient error at update_id=102 must NOT advance last_update_id
    async def transient_ingest(update, *, shared_caption=None):
        if update.update_id == 102:
            raise TransientMessagingError("Temporary network drop")
        return await orig_ingest(update, shared_caption=shared_caption)

    worker.ingest_message_uc.execute = transient_ingest  # type: ignore[assignment]
    gw.enqueue_update(_make_update(update_id=102, message_id=102, text="Pagué 40.000 mercado"))
    with pytest.raises(TransientMessagingError):
        run_sync(worker.poll_once())
    assert container.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 101
