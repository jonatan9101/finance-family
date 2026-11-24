from datetime import date
from typing import Dict, List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.schemas import (
    ApproveMovementRequest,
    CorrectMovementRequest,
    DiscardMovementRequest,
    FinancialEntryResponse,
    FinancialSummaryResponse,
)
from backend.app.application.use_cases.exceptions import (
    EntityNotFoundApplicationException,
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


def _map_entry(e, account_names: Optional[Dict[str, str]] = None) -> FinancialEntryResponse:
    acc_name = account_names.get(e.account_id) if (account_names and e.account_id) else None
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
        source_type="image" if (e.source_reference and e.source_reference.storage_path) else "whatsapp_text",
        file_name=e.source_reference.storage_path if e.source_reference else None,
        evidence_snippet=e.source_reference.original_text if e.source_reference else None,
        approved_by=e.approved_by,
        reviewed_at=e.approved_at.isoformat() if e.approved_at else (e.discarded_at.isoformat() if e.discarded_at else None),
        discard_reason=e.discard_reason,
    )


@router.get("/movements", response_model=List[FinancialEntryResponse])
async def list_movements(
    household_id: str,
    status_filter: Optional[str] = Query(None, alias="status"),
    movement_type: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[FinancialEntryResponse]:
    household = container.household_repo.get_by_id(household_id)
    if not household:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not household.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")

    rev_status = ReviewStatus(status_filter) if status_filter else None
    mov_type = MovementType(movement_type) if movement_type else None

    entries = container.financial_entry_repo.list_entries(
        household_id=household_id,
        status=rev_status,
        movement_type=mov_type,
        category_name=category,
    )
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
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except UnauthorizedHouseholdAccessException:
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
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except UnauthorizedHouseholdAccessException:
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
    except (HouseholdNotFoundException, FinancialEntryNotFoundException, EntityNotFoundApplicationException) as e:
        raise HTTPException(status_code=404, detail=str(e))
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para modificar movimientos en este hogar")
    except InvariantViolationException as e:
        raise HTTPException(status_code=400, detail=str(e))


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


@router.get("/exports/csv")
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
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=movimientos_{household_id}.csv"},
        )
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No autorizado para exportar datos de este hogar")
