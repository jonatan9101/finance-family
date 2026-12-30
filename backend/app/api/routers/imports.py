from typing import List
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.error_handlers import raise_ai_http_exception
from backend.app.api.schemas import (
    ImportBatchResponse,
    ImportReceiptApiResponse,
    ImportWhatsAppApiResponse,
)
from backend.app.application.ports.ai_exceptions import AIException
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


@router.post("/whatsapp", response_model=ImportWhatsAppApiResponse, status_code=status.HTTP_201_CREATED)
async def import_whatsapp(
    household_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> ImportWhatsAppApiResponse:
    content_bytes = await file.read()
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


@router.post("/receipt", response_model=ImportReceiptApiResponse, status_code=status.HTTP_201_CREATED)
async def import_receipt(
    household_id: str,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> ImportReceiptApiResponse:
    file_bytes = await file.read()
    mime_type = file.content_type or "image/jpeg"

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
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[ImportBatchResponse]:
    household = container.household_repo.get_by_id(household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not household.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")

    batches = container.batch_repo.list_by_household(household_id)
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
