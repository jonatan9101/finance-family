"""Unit tests for Hexagonal purity (application/ imports), TelegramBotApiAdapter, MockMessagingGateway, and SecretRedactingLogFilter."""

import ast
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import httpx
import pytest
from backend.app.application.ports.messaging_gateway import (
    IncomingMessagingUpdate,
    InvalidMessagingMediaException,
    MessagingOutboundPort,
    MessagingUpdateSourcePort,
    TransientMessagingError,
)
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.infrastructure.messaging.log_security import (
    SecretRedactingLogFilter,
    configure_messaging_log_security,
    redact_secrets,
)
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.infrastructure.messaging.telegram_bot_api_adapter import (
    TelegramBotApiAdapter,
    detect_supported_mime_by_magic_bytes,
)
from backend.tests.async_helper import run_sync


def test_application_layer_does_not_import_infrastructure() -> None:
    app_dir = Path(__file__).resolve().parents[2] / "app" / "application"
    for py_file in app_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("backend.app.infrastructure"), (
                        f"Hexagonal leak '{alias.name}' in {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("backend.app.infrastructure"), (
                    f"Hexagonal leak '{node.module}' in {py_file}"
                )


def test_magic_bytes_detection_covers_jpeg_png_webp_pdf_and_rejects_spoofed() -> None:
    assert detect_supported_mime_by_magic_bytes(b"\xff\xd8\xff\xe0jpeg") == "image/jpeg"
    assert detect_supported_mime_by_magic_bytes(b"\x89PNG\r\n\x1a\npng") == "image/png"
    assert detect_supported_mime_by_magic_bytes(b"RIFF\x10\x00\x00\x00WEBPvp8") == "image/webp"
    assert detect_supported_mime_by_magic_bytes(b"%PDF-1.7\nbody") == "application/pdf"
    assert detect_supported_mime_by_magic_bytes(b"MZexecutable") is None
    assert detect_supported_mime_by_magic_bytes(b"<html>fake</html>") is None


def test_telegram_adapter_get_updates_parses_photo_document_migration_and_ignores_edits() -> None:
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getUpdates"):
            captured_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": [
                        {
                            "update_id": 10,
                            "message": {
                                "message_id": 1,
                                "date": 1735387200,
                                "chat": {"id": -100111, "type": "supergroup", "title": "Familia"},
                                "from": {"first_name": "Ana", "last_name": "Gomez"},
                                "photo": [
                                    {"file_id": "small_id", "file_size": 100},
                                    {"file_id": "largest_id", "file_size": 2500},
                                ],
                                "caption": "Mercado $85.000",
                                "media_group_id": "mg-1",
                            },
                        },
                        {
                            "update_id": 11,
                            "edited_message": {
                                "message_id": 1,
                                "date": 1735387260,
                                "chat": {"id": -100111, "type": "supergroup"},
                                "text": "Edición que debe ignorarse",
                            },
                        },
                        {
                            "update_id": 12,
                            "message": {
                                "message_id": 2,
                                "date": 1735387300,
                                "chat": {"id": -222, "type": "group", "title": "Viejo"},
                                "migrate_to_chat_id": -100999888,
                            },
                        },
                        {
                            "update_id": 13,
                            "message": {
                                "message_id": 3,
                                "date": 1735387350,
                                "chat": {"id": -100111, "type": "supergroup"},
                                "sticker": {"file_id": "stk-1"},
                            },
                        },
                    ],
                },
            )
        return httpx.Response(404)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TelegramBotApiAdapter("123456:ABC-DEF_secretToken", client=client)
            return await adapter.get_updates(offset=10, timeout_seconds=30)

    updates = run_sync(_run())
    assert captured_payloads == [{"timeout": 30, "allowed_updates": ["message"], "offset": 10}]
    assert len(updates) == 3  # edited_message ignored

    assert updates[0].attachment_file_id == "largest_id"
    assert updates[0].sender_name == "Ana Gomez"
    assert updates[0].media_group_id == "mg-1"
    assert updates[0].caption == "Mercado $85.000"

    assert updates[1].migrate_to_chat_id == "-100999888"
    assert updates[2].is_unsupported_media is True


def test_telegram_adapter_download_streaming_size_limit_and_magic_bytes() -> None:
    files = {
        "ok_pdf": (b"%PDF-1.4\ncontent", "docs/recibo.pdf", 16),
        "bad_magic": (b"not-a-pdf-at-all", "docs/fake.pdf", 16),
        "too_big_stream": (b"%PDF-1.4\n" + (b"A" * 2048), "docs/big.pdf", 100),  # lies about declared size
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getFile"):
            fid = json.loads(request.content.decode("utf-8"))["file_id"]
            _, fpath, fsize = files[fid]
            return httpx.Response(200, json={"ok": True, "result": {"file_path": fpath, "file_size": fsize}})
        for _, (content, fpath, _) in files.items():
            if request.url.path.endswith(f"/{fpath}"):
                return httpx.Response(200, content=content)
        return httpx.Response(404)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TelegramBotApiAdapter("123456:ABC-DEF_secretToken", client=client)
            ok = await adapter.download_file("ok_pdf", max_bytes=1024)
            assert ok.mime_type == "application/pdf"
            assert ok.size_bytes == 16

            with pytest.raises(InvalidMessagingMediaException, match="firma binaria"):
                await adapter.download_file("bad_magic", max_bytes=1024)

            with pytest.raises(InvalidMessagingMediaException, match="límite máximo"):
                await adapter.download_file("too_big_stream", max_bytes=512)

    run_sync(_run())


def test_telegram_adapter_raises_transient_error_on_429_or_503() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"ok": False})

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TelegramBotApiAdapter("123456:ABC-DEF_secretToken", client=client)
            with pytest.raises(TransientMessagingError):
                await adapter.get_updates(offset=None, timeout_seconds=1)

    run_sync(_run())


def test_mock_messaging_gateway_implements_both_isp_ports() -> None:
    gw = MockMessagingGateway()
    gw.register_file("f1", b"\x89PNG\r\n\x1a\npngbytes", "foto.png")
    gw.enqueue_update(
        IncomingMessagingUpdate(
            update_id=5,
            provider=MessagingProvider.TELEGRAM,
            chat_id="-1001",
            chat_type="supergroup",
            chat_title="Familia",
            message_id=10,
            sender_name="Luis",
            sent_at=datetime.now(timezone.utc),
            text="Pagué 20.000",
        )
    )

    updates = run_sync(gw.get_updates(offset=5))
    assert len(updates) == 1
    assert run_sync(gw.get_updates(offset=6)) == []

    dl = run_sync(gw.download_file("f1"))
    assert dl.mime_type == "image/png"

    run_sync(gw.send_message("-1001", "Conectado"))
    assert gw.sent_messages == [("-1001", "Conectado")]


def test_secret_redacting_log_filter_and_httpx_silencing(caplog) -> None:
    configure_messaging_log_security()
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING

    sample = (
        "POST https://api.telegram.org/bot99887766:AAH-SecretToken_12345/getUpdates "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig"
    )
    redacted = redact_secrets(sample)
    assert "99887766:AAH-SecretToken_12345" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9.secret.sig" not in redacted
    assert "bot***REDACTED***" in redacted
    assert "Bearer ***REDACTED***" in redacted

    test_logger = logging.getLogger("test.redaction")
    caplog.handler.addFilter(SecretRedactingLogFilter())
    with caplog.at_level(logging.INFO, logger="test.redaction"):
        test_logger.info("Calling %s with %s", "https://api.telegram.org/bot112233:ZZZ_Token/sendMessage", "Bearer abc.def.ghi")

    assert "112233:ZZZ_Token" not in caplog.text
    assert "abc.def.ghi" not in caplog.text
    assert "bot***REDACTED***" in caplog.text
    assert "Bearer ***REDACTED***" in caplog.text
