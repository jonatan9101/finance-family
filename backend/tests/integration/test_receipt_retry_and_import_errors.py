"""Integration & unit tests for receipt retry via reset_for_retry, OCR error handling, and /imports AI HTTP mapping (A5 & M1)."""

import io
import pytest
from backend.app.application.ports.ai_exceptions import (
    LLMAuthenticationException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse
from backend.app.bootstrap import build_container, set_container
from backend.app.domain.shared.enums import ImportStatus, ProcessingStatus
from backend.app.domain.shared.exceptions import InvalidCurrencyException
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient
from backend.tests.async_helper import run_sync


class _ControlledOcr(ImageTextExtractor):
    def __init__(self, text: str, is_success: bool = True, error_message: str | None = None) -> None:
        self.text = text
        self.is_success = is_success
        self.error_message = error_message

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        return OCRResult(
            text=self.text,
            confidence=0.9 if self.is_success else 0.0,
            is_success=self.is_success,
            error_message=self.error_message,
        )


def test_receipt_transient_429_maps_http_429_sanitizes_summary_and_succeeds_on_retry_via_reset_for_retry(
    tmp_path,
) -> None:
    container = build_container(
        db_path=str(tmp_path / "retry_receipt.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)
    headers = {"X-User-Id": "admin-receipt"}

    hh_id = client.post(
        "/api/households",
        json={"name": "Hogar Recibo Retry", "default_currency": "COP"},
        headers=headers,
    ).json()["id"]

    # Non-formal receipt text that passes financial pre-qualification and invokes LLM
    container.import_receipt_uc.ocr_extractor = _ControlledOcr(
        "Panaderia del barrio\nAyer dejamos 42 mil pesos en panes"
    )

    class _FailOnceLLM(LLMProvider):
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, prompt: str, **kwargs) -> LLMResponse:
            self.calls += 1
            if self.calls == 1:
                raise LLMRateLimitException("429 raw upstream secret_payload_leak")
            import json

            return LLMResponse(
                content=json.dumps(
                    {
                        "has_movement": True,
                        "movement_type": "expense",
                        "amount": 42000,
                        "currency": "COP",
                        "description": "Panaderia del barrio",
                        "category_suggestion": "Alimentación",
                        "evidence_text": "42 mil pesos en panes",
                        "event_status": "completed",
                        "confidence": 0.92,
                    }
                ),
                model="mock-retry",
            )

    fail_once_llm = _FailOnceLLM()
    container.import_receipt_uc.extract_and_index_service.extractor = HybridFinancialExtractor(
        llm_provider=fail_once_llm
    )

    receipt_bytes = b"\x89PNG\r\n\x1a\nRECEIPT_RETRY_TEST_BYTES"

    # Attempt 1: LLM fails with 429 -> API returns HTTP 429 (NOT 500!), batch is FAILED with sanitized summary
    res_1 = client.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("panaderia.png", io.BytesIO(receipt_bytes), "image/png")},
        headers=headers,
    )
    assert res_1.status_code == 429
    assert "secret_payload_leak" not in res_1.text

    batches_after_1 = client.get(f"/api/households/{hh_id}/imports", headers=headers).json()
    assert len(batches_after_1) == 1
    failed_batch_id = batches_after_1[0]["id"]
    assert batches_after_1[0]["status"] == ImportStatus.FAILED.value
    assert "secret_payload_leak" not in (batches_after_1[0]["error_summary"] or "")
    assert client.get(f"/api/households/{hh_id}/movements", headers=headers).json() == []

    # Attempt 2: Upload the EXACT SAME receipt file -> MUST NOT return 409; reactivates batch via reset_for_retry()!
    res_2 = client.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("panaderia.png", io.BytesIO(receipt_bytes), "image/png")},
        headers=headers,
    )
    assert res_2.status_code == 201
    body_2 = res_2.json()
    assert body_2["batch_id"] == failed_batch_id
    assert body_2["status"] == ImportStatus.COMPLETED.value
    assert body_2["candidate_created"] is True
    assert fail_once_llm.calls == 2

    # SourceItem is now marked PROCESSED in DB (not stuck in PENDING/FAILED)
    items = container.source_item_repo.list_by_batch(hh_id, failed_batch_id)
    assert len(items) == 1
    assert items[0].processing_status == ProcessingStatus.PROCESSED

    # Attempt 3: Now that the batch succeeded, re-uploading the same receipt truly blocks with 409 Conflict!
    res_3 = client.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("panaderia.png", io.BytesIO(receipt_bytes), "image/png")},
        headers=headers,
    )
    assert res_3.status_code == 409


def test_receipt_ocr_failure_returns_422_and_save_after_completed_does_not_mask_exception(
    tmp_path,
) -> None:
    container = build_container(
        db_path=str(tmp_path / "ocr_err.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)
    headers = {"X-User-Id": "admin-ocr"}

    hh_id = client.post(
        "/api/households",
        json={"name": "Hogar OCR", "default_currency": "COP"},
        headers=headers,
    ).json()["id"]

    # 1. OCR is_success=False returns 422 and persists 0 SourceItems
    container.import_receipt_uc.ocr_extractor = _ControlledOcr(
        text="", is_success=False, error_message="No fue posible leer la imagen del comprobante."
    )
    res_bad_ocr = client.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("borroso.png", io.BytesIO(b"\x89PNG\r\n\x1a\nBLURRY_BYTES"), "image/png")},
        headers=headers,
    )
    assert res_bad_ocr.status_code == 422
    assert container.batch_repo.list_by_household(hh_id) == []

    # 2. Failure on final batch_repo.save after mark_completed() MUST NOT mask original error with InvariantViolationException
    container.import_receipt_uc.ocr_extractor = _ControlledOcr(
        text="Transferencia exitosa Bancolombia\nTotal pagado: $30.000", is_success=True
    )
    orig_save = container.batch_repo.save
    save_calls = {"n": 0}

    def failing_final_save(batch):
        save_calls["n"] += 1
        if batch.status == ImportStatus.COMPLETED:
            raise RuntimeError("Simulated DB failure on final batch save")
        return orig_save(batch)

    container.batch_repo.save = failing_final_save  # type: ignore[assignment]
    from backend.app.application.use_cases.imports.import_receipt_use_case import ImportReceiptRequest

    with pytest.raises(RuntimeError, match="Simulated DB failure on final batch save"):
        run_sync(
            container.import_receipt_uc.execute(
                ImportReceiptRequest(
                    household_id=hh_id,
                    user_id="admin-ocr",
                    filename="ok.png",
                    file_bytes=b"\x89PNG\r\n\x1a\nVALID_BYTES_FINAL_SAVE_FAIL",
                    mime_type="image/png",
                )
            )
        )


def test_imports_endpoints_map_ai_401_504_502_and_domain_exception_400(tmp_path) -> None:
    container = build_container(
        db_path=str(tmp_path / "ai_codes.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)
    headers = {"X-User-Id": "admin-codes"}

    hh_id = client.post(
        "/api/households",
        json={"name": "Hogar Codes", "default_currency": "COP"},
        headers=headers,
    ).json()["id"]

    container.import_receipt_uc.ocr_extractor = _ControlledOcr(
        text="Ayer en el mercado dejamos 25 mil pesos", is_success=True
    )

    for idx, (exc, expected_status) in enumerate(
        [
            (LLMAuthenticationException("bad key"), 401),
            (LLMTimeoutException("timeout"), 504),
            (LLMValidationException("bad schema"), 502),
            (InvalidCurrencyException("Moneda no soportada"), 400),
        ]
    ):
        class _RaisingLLM(LLMProvider):
            def __init__(self, err: Exception) -> None:
                self.err = err

            async def generate(self, prompt: str, **kwargs) -> LLMResponse:
                raise self.err

        container.import_receipt_uc.extract_and_index_service.extractor = HybridFinancialExtractor(
            llm_provider=_RaisingLLM(exc)
        )
        res = client.post(
            f"/api/households/{hh_id}/imports/receipt",
            files={"file": (f"r_{idx}.png", io.BytesIO(b"\x89PNG\r\n\x1a\n" + f"BYTES_{idx}".encode()), "image/png")},
            headers=headers,
        )
        assert res.status_code == expected_status, f"Expected {expected_status} for {exc}, got {res.status_code}"
