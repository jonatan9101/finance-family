from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.error_handlers import raise_ai_http_exception
from backend.app.api.rate_limit import rate_limit
from backend.app.api.schemas import (
    ImportBatchResponse,
    ImportReceiptApiResponse,
    ImportWhatsAppApiResponse,
)
from backend.app.application.ports.ai_exceptions import AIException
from backend.app.application.services.media_validation import (
    MAX_RECEIPT_UPLOAD_BYTES,
    MAX_WHATSAPP_UPLOAD_BYTES,
)
from backend.app.application.use_cases.exceptions import (
    DuplicateImportApplicationException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
    UnreadableReceiptApplicationException,
)
from backend.app.application.use_cases.imports.import_receipt_use_case import ImportReceiptRequest
from backend.app.application.use_cases.imports.import_whatsapp_use_case import ImportWhatsAppRequest
from backend.app.bootstrap import AppContainer

router = APIRouter(prefix="/api/households/{household_id}/imports", tags=["Imports"])
_UPLOAD_CHUNK_SIZE = 64 * 1024  # 64 KB


async def _read_upload_bounded(file: UploadFile, max_bytes: int, label: str) -> bytes:
    """Streams an uploaded file in chunks and aborts with HTTP 413 as soon as max_bytes is exceeded."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            max_mb = max(1, max_bytes // (1024 * 1024))
            raise HTTPException(
                status_code=getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413),
                detail=f"El archivo de {label} excede el tamaño máximo permitido ({max_mb} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/whatsapp",
    response_model=ImportWhatsAppApiResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(bucket="import_whatsapp", max_requests=10, window_seconds=60))],
)
async def import_whatsapp(
    household_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> ImportWhatsAppApiResponse:
    content_bytes = await _read_upload_bounded(file, MAX_WHATSAPP_UPLOAD_BYTES, "conversación")
    try:
        content_text = content_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content_text = content_bytes.decode("latin-1")

    req = ImportWhatsAppRequest(
        household_id=household_id,
        user_id=user_id,
        filename=file.filename or "whatsapp_chat.txt",
        content=content_text,
    )
    try:
        res = await container.import_whatsapp_uc.execute(req)
        return ImportWhatsAppApiResponse(
            batch_id=res.batch_id,
            total_messages=res.total_messages,
            candidates_extracted=res.candidates_extracted,
            status=res.status,
            message=res.message,
        )
    except DuplicateImportApplicationException as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")
    except AIException as exc:
        raise_ai_http_exception(exc, context="importación")


@router.post(
    "/receipt",
    response_model=ImportReceiptApiResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(bucket="import_receipt", max_requests=10, window_seconds=60))],
)
async def import_receipt(
    household_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> ImportReceiptApiResponse:
    file_bytes = await _read_upload_bounded(file, MAX_RECEIPT_UPLOAD_BYTES, "comprobante")
    mime_type = file.content_type or "application/octet-stream"

    req = ImportReceiptRequest(
        household_id=household_id,
        user_id=user_id,
        filename=file.filename or "receipt.jpg",
        file_bytes=file_bytes,
        mime_type=mime_type,
    )
    try:
        res = await container.import_receipt_uc.execute(req)
        return ImportReceiptApiResponse(
            batch_id=res.batch_id,
            status=res.status,
            extracted_text_preview=res.extracted_text_preview,
            candidate_created=res.candidate_created,
            candidate_id=res.candidate_id,
            message=res.message,
        )
    except DuplicateImportApplicationException as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except UnreadableReceiptApplicationException as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")
    except AIException as exc:
        raise_ai_http_exception(exc, context="lectura del comprobante")


@router.get("", response_model=List[ImportBatchResponse])
async def list_import_batches(
    household_id: str,
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[ImportBatchResponse]:
    household = container.household_repo.get_by_id(household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not household.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")

    batches = container.batch_repo.list_by_household(household_id)
    if offset:
        batches = batches[offset:]
    if limit is not None:
        batches = batches[:limit]
    return [
        ImportBatchResponse(
            id=b.id,
            household_id=b.household_id,
            source_type=b.source_type.value,
            original_filename=b.original_filename,
            status=b.status.value,
            total_items=b.total_items,
            processed_items=b.processed_items,
            error_summary=b.error_summary,
            created_at=b.created_at.isoformat(),
        )
        for b in batches
    ]
