from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.schemas import (
    AccountResponse,
    AddMemberRequest,
    CreateAccountRequest,
    CreateHouseholdRequest,
    HouseholdResponse,
)
from backend.app.bootstrap import AppContainer
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import AccountType
from backend.app.domain.shared.exceptions import InvariantViolationException

router = APIRouter(prefix="/api/households", tags=["Households"])


def _map_account(a) -> AccountResponse:
    return AccountResponse(
        id=a.id,
        household_id=a.household_id,
        name=a.name,
        account_type=a.account_type.value,
        currency=a.currency.code,
        institution=a.institution,
        last4=a.last4,
        status=a.status.value,
        created_at=a.created_at.isoformat(),
    )


def _map_household(h: Household) -> HouseholdResponse:
    return HouseholdResponse(
        id=h.id,
        name=h.name,
        status=h.status.value,
        default_currency=h.default_currency.code,
        members=list(h.members),
        accounts=[_map_account(a) for a in h.list_accounts()],
        created_at=h.created_at.isoformat(),
    )


@router.post("", response_model=HouseholdResponse, status_code=status.HTTP_201_CREATED)
async def create_household(
    req: CreateHouseholdRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> HouseholdResponse:
    household = Household.create(
        name=req.name,
        creator_user_id=user_id,
        default_currency=req.default_currency,
    )
    container.household_repo.save(household)
    return _map_household(household)


@router.get("", response_model=List[HouseholdResponse])
async def list_households(
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[HouseholdResponse]:
    households = container.household_repo.list_for_user(user_id)
    return [_map_household(h) for h in households]


@router.get("/{household_id}", response_model=HouseholdResponse)
async def get_household(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> HouseholdResponse:
    h = container.household_repo.get_by_id(household_id)
    if not h:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not h.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para acceder a este hogar")
    return _map_household(h)


@router.post("/{household_id}/members", response_model=HouseholdResponse)
async def add_member(
    household_id: str,
    req: AddMemberRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> HouseholdResponse:
    h = container.household_repo.get_by_id(household_id)
    if not h:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not h.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para gestionar miembros de este hogar")

    h.add_member(req.user_id)
    container.household_repo.save(h)
    return _map_household(h)


@router.get("/{household_id}/accounts", response_model=List[AccountResponse])
async def list_accounts(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> List[AccountResponse]:
    h = container.household_repo.get_by_id(household_id)
    if not h:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not h.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para consultar cuentas de este hogar")
    return [_map_account(a) for a in h.list_accounts()]


@router.post("/{household_id}/accounts", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
async def create_account(
    household_id: str,
    req: CreateAccountRequest,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> AccountResponse:
    h = container.household_repo.get_by_id(household_id)
    if not h:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not h.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para crear cuentas en este hogar")

    try:
        acc_type = AccountType(req.account_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Tipo de cuenta inválido: '{req.account_type}'")

    try:
        account = h.add_account(
            name=req.name,
            account_type=acc_type,
            currency=req.currency,
            institution=req.institution,
            last4=req.last4,
        )
        container.household_repo.save(h)
        return _map_account(account)
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/{household_id}/accounts/{account_id}", response_model=AccountResponse)
async def deactivate_account(
    household_id: str,
    account_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> AccountResponse:
    h = container.household_repo.get_by_id(household_id)
    if not h:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    if not h.is_member(user_id):
        raise HTTPException(status_code=403, detail="No autorizado para gestionar cuentas en este hogar")
    try:
        account = h.deactivate_account(account_id)
        container.household_repo.save(h)
        return _map_account(account)
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))
