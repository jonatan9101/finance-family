from datetime import date
import logging
import os
import re
from typing import Dict, List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.rate_limit import rate_limit
from backend.app.api.schemas import (
    ApproveMovementRequest,
    CorrectMovementRequest,
    DiscardMovementRequest,
    EvidenceUrlResponse,
    FinancialEntryResponse,
    FinancialSummaryResponse,
)
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    StorageException,
)
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
    EvidenceNotFoundException,
    FinancialEntryNotFoundException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.application.use_cases.financial_entries import (
    ApproveFinancialEntryCommand,
    CorrectFinancialEntryCommand,
    DiscardFinancialEntryCommand,
)
from backend.app.bootstrap import AppContainer
from backend.app.domain.shared.enums import MovementType, ReviewStatus
from backend.app.domain.shared.exceptions import InvariantViolationException

router = APIRouter(prefix="/api/households/{household_id}", tags=["Movements"])
security_logger = logging.getLogger("backend.app.security")


def _map_entry(e, account_names: Optional[Dict[str, str]] = None) -> FinancialEntryResponse:
    acc_name = account_names.get(e.account_id) if (account_names and e.account_id) else None
    ref = e.source_reference
    if ref and ref.source_type is not None:
        source_type_val = ref.source_type.value
    elif ref and ref.storage_path:
        source_type_val = "document" if ref.storage_path.lower().endswith(".pdf") else "image"
    else:
        source_type_val = "whatsapp_text"

    return FinancialEntryResponse(
        id=e.id,
        household_id=e.household_id,
        account_id=e.account_id,
        account_name=acc_name,
        movement_type=e.movement_type.value,
        amount=f"{e.amount.amount:.2f}",
        currency=e.amount.currency.code,
        transaction_date=e.transaction_date.value.isoformat(),
        category=e.category.name,
        description=e.description,
        review_status=e.review_status.value,
        source_type=source_type_val,
        sender=ref.sender if ref else None,
        has_evidence_file=bool(ref and ref.storage_path),
        file_name=os.path.basename(ref.storage_path) if (ref and ref.storage_path) else None,
        evidence_snippet=ref.original_text if ref else None,
        approved_by=e.approved_by,
        reviewed_at=e.approved_at.isoformat() if e.approved_at else (e.discarded_at.isoformat() if e.discarded_at else None),
        discard_reason=e.discard_reason,
    )


@router.get("/movements", response_model=List[FinancialEntryResponse])
async def list_movements(
    household_id: str,
    status_filter: Optional[ReviewStatus] = Query(None, alias="status"),
    movement_type: Optional[MovementType] = Query(None),
    category: Optional[str] = Query(None, max_length=80),
    limit: Optional[int] = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[FinancialEntryResponse]:
    household = container.household_repo.get_by_id(household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not household.is_member(user_id):
        security_logger.warning("Audit event=forbidden_access resource=movements household_id=%s", household_id)
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")

    entries = container.financial_entry_repo.list_entries(
        household_id=household_id,
        status=status_filter,
        movement_type=movement_type,
        category_name=category,
    )
    if offset:
        entries = entries[offset:]
    if limit is not None:
        entries = entries[:limit]
    account_names = {a.id: a.name for a in household.list_accounts()}
    return [_map_entry(e, account_names) for e in entries]


@router.post("/movements/{entry_id}/approve", response_model=FinancialEntryResponse)
async def approve_movement(
    household_id: str,
    entry_id: str,
    req_body: Optional[ApproveMovementRequest] = Body(default=None),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> FinancialEntryResponse:
    cmd = ApproveFinancialEntryCommand(
        household_id=household_id,
        entry_id=entry_id,
        user_id=user_id,
        account_id=req_body.account_id if req_body else None,
    )
    try:
        updated = container.approve_entry_uc.execute(cmd)
        hh = container.household_repo.get_by_id(household_id)
        account_names = {a.id: a.name for a in hh.list_accounts()} if hh else {}
        return _map_entry(updated, account_names)
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException):
        raise HTTPException(status_code=404, detail="Movimiento o hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        security_logger.warning("Audit event=forbidden_access action=approve_movement household_id=%s", household_id)
        raise HTTPException(status_code=403, detail="No autorizado para modificar movimientos en este hogar")
    except InvariantViolationException as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/movements/{entry_id}/correct", response_model=FinancialEntryResponse)
@router.patch("/movements/{entry_id}/correct", response_model=FinancialEntryResponse)
async def correct_movement(
    household_id: str,
    entry_id: str,
    req_body: CorrectMovementRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> FinancialEntryResponse:
    cmd = CorrectFinancialEntryCommand(
        household_id=household_id,
        entry_id=entry_id,
        user_id=user_id,
        amount=req_body.amount,
        category_name=req_body.category,
        description=req_body.description,
        transaction_date=req_body.transaction_date.isoformat(),
        currency=req_body.currency,
        account_id=req_body.account_id,
    )
    try:
        updated = container.correct_entry_uc.execute(cmd)
        hh = container.household_repo.get_by_id(household_id)
        account_names = {a.id: a.name for a in hh.list_accounts()} if hh else {}
        return _map_entry(updated, account_names)
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException):
        raise HTTPException(status_code=404, detail="Movimiento o hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        security_logger.warning("Audit event=forbidden_access action=approve_movement household_id=%s", household_id)
        raise HTTPException(status_code=403, detail="No autorizado para modificar movimientos en este hogar")
    except InvariantViolationException as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/movements/{entry_id}/discard", response_model=FinancialEntryResponse)
async def discard_movement(
    household_id: str,
    entry_id: str,
    req_body: DiscardMovementRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> FinancialEntryResponse:
    cmd = DiscardFinancialEntryCommand(
        household_id=household_id,
        entry_id=entry_id,
        user_id=user_id,
        reason=req_body.reason,
    )
    try:
        updated = container.discard_entry_uc.execute(cmd)
        return _map_entry(updated)
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException):
        raise HTTPException(status_code=404, detail="Movimiento o hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        security_logger.warning("Audit event=forbidden_access action=approve_movement household_id=%s", household_id)
        raise HTTPException(status_code=403, detail="No autorizado para modificar movimientos en este hogar")
    except InvariantViolationException as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/movements/{entry_id}/evidence-url", response_model=EvidenceUrlResponse)
async def get_movement_evidence_url(
    household_id: str,
    entry_id: str,
    response: Response,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> EvidenceUrlResponse:
    try:
        dto = container.get_movement_evidence_url_uc.get_evidence_url(
            household_id=household_id,
            entry_id=entry_id,
            user_id=user_id,
        )
        response.headers["Cache-Control"] = "no-store"
        security_logger.info("Audit event=evidence_url_issued household_id=%s entry_id=%s", household_id, entry_id)
        return EvidenceUrlResponse(
            url=dto.url,
            expires_in_seconds=dto.expires_in_seconds,
            mime_type=dto.mime_type,
            file_name=dto.file_name,
        )
    except (
        HouseholdNotFoundException,
        FinancialEntryNotFoundException,
        EvidenceNotFoundException,
        EntityNotFoundApplicationException,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (FileNotFoundStorageException, FileNotFoundError):
        raise HTTPException(
            status_code=404,
            detail="El archivo del comprobante no está disponible.",
        )
    except UnauthorizedHouseholdAccessException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except StorageException:
        raise HTTPException(
            status_code=502,
            detail="No pudimos recuperar el comprobante en este momento. Intenta nuevamente.",
        )


@router.get("/movements/{entry_id}/evidence-file")
async def get_movement_evidence_file(
    household_id: str,
    entry_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> Response:
    try:
        dto = container.get_movement_evidence_url_uc.get_evidence_file(
            household_id=household_id,
            entry_id=entry_id,
            user_id=user_id,
        )
        safe_name = (
            dto.file_name.replace('"', "").replace("\r", "").replace("\n", "")
        )
        return Response(
            content=dto.content,
            media_type=dto.mime_type,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'inline; filename="{safe_name}"',
            },
        )
    except (
        HouseholdNotFoundException,
        FinancialEntryNotFoundException,
        EvidenceNotFoundException,
        EntityNotFoundApplicationException,
    ) as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (FileNotFoundStorageException, FileNotFoundError):
        raise HTTPException(
            status_code=404,
            detail="El archivo del comprobante no está disponible.",
        )
    except UnauthorizedHouseholdAccessException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except StorageException:
        raise HTTPException(
            status_code=502,
            detail="No pudimos recuperar el comprobante en este momento. Intenta nuevamente.",
        )


@router.get("/reports/summary", response_model=FinancialSummaryResponse)
async def get_financial_summary(
    household_id: str,
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> FinancialSummaryResponse:
    try:
        summary = container.get_report_uc.execute(
            household_id=household_id,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
        )
        return FinancialSummaryResponse(
            household_id=household_id,
            total_income=f"{summary.total_income:.2f}",
            total_expense=f"{summary.total_expense:.2f}",
            net_balance=f"{summary.net_balance:.2f}",
            approved_count=summary.approved_count,
            pending_count=summary.pending_count,
            discarded_count=summary.discarded_count,
        )
    except (HouseholdNotFoundException, EntityNotFoundApplicationException):
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para acceder a reportes de este hogar")


@router.get(
    "/exports/csv",
    dependencies=[Depends(rate_limit(bucket="export_csv", max_requests=20, window_seconds=60))],
)
async def export_movements_csv(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> Response:
    try:
        csv_data = container.export_csv_uc.execute(
            household_id=household_id,
            user_id=user_id,
        )
        safe_hh = re.sub(r"[^a-zA-Z0-9_-]", "", household_id)[:64] or "hogar"
        security_logger.info("Audit event=csv_exported household_id=%s", household_id)
        return Response(
            content=csv_data,
            media_type="text/csv; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="movimientos_{safe_hh}.csv"',
            },
        )
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        security_logger.warning("Audit event=forbidden_access action=export_csv household_id=%s", household_id)
        raise HTTPException(status_code=403, detail="No autorizado para exportar datos de este hogar")
