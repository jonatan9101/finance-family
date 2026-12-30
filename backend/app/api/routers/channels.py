from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.api.dependencies import get_container_dep, get_current_user_id
from backend.app.api.rate_limit import rate_limit
from backend.app.api.schemas import (
    TelegramChannelStatusResponse,
    TelegramPairingCodeResponse,
)
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    TelegramChannelStatusDTO,
)
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.bootstrap import AppContainer
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    InvariantViolationException,
)

router = APIRouter(prefix="/api/households/{household_id}/channels/telegram", tags=["Channels"])


def _map_status(dto: TelegramChannelStatusDTO) -> TelegramChannelStatusResponse:
    return TelegramChannelStatusResponse(
        provider=dto.provider,
        status=dto.status,
        status_label=dto.status_label,
        chat_title=dto.chat_title,
        linked_at=dto.linked_at.isoformat() if dto.linked_at else None,
        pairing_expires_at=dto.pairing_expires_at.isoformat() if dto.pairing_expires_at else None,
        bot_username=dto.bot_username,
        can_manage=dto.can_manage,
    )


@router.get("", response_model=TelegramChannelStatusResponse)
async def get_telegram_channel_status(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> TelegramChannelStatusResponse:
    try:
        dto = container.manage_telegram_channel_uc.get_status(household_id, user_id)
        return _map_status(dto)
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este hogar.")


@router.post(
    "/pairing-code",
    response_model=TelegramPairingCodeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit(bucket="telegram_pairing_code", max_requests=5, window_seconds=600))],
)
async def generate_telegram_pairing_code(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> TelegramPairingCodeResponse:
    try:
        dto = container.manage_telegram_channel_uc.generate_pairing_code(household_id, user_id)
        return TelegramPairingCodeResponse(
            code=dto.code,
            command=dto.command,
            expires_at=dto.expires_at.isoformat(),
            expires_in_seconds=dto.expires_in_seconds,
            bot_username=dto.bot_username,
            status=dto.status,
        )
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except AdminRoleRequiredException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este hogar.")
    except ChannelAlreadyLinkedException as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/pause", response_model=TelegramChannelStatusResponse)
async def pause_telegram_channel(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> TelegramChannelStatusResponse:
    try:
        dto = container.manage_telegram_channel_uc.pause(household_id, user_id)
        return _map_status(dto)
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except AdminRoleRequiredException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este hogar.")
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/resume", response_model=TelegramChannelStatusResponse)
async def resume_telegram_channel(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> TelegramChannelStatusResponse:
    try:
        dto = container.manage_telegram_channel_uc.resume(household_id, user_id)
        return _map_status(dto)
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except AdminRoleRequiredException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este hogar.")
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("", response_model=TelegramChannelStatusResponse)
async def unlink_telegram_channel(
    household_id: str,
    user_id: str = Depends(get_current_user_id),
    container: AppContainer = Depends(get_container_dep),
) -> TelegramChannelStatusResponse:
    try:
        dto = container.manage_telegram_channel_uc.unlink(household_id, user_id)
        return _map_status(dto)
    except HouseholdNotFoundException:
        raise HTTPException(status_code=404, detail="Hogar no encontrado")
    except AdminRoleRequiredException as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except UnauthorizedHouseholdAccessException:
        raise HTTPException(status_code=403, detail="No tienes permiso para acceder a este hogar.")
    except InvariantViolationException as exc:
        raise HTTPException(status_code=400, detail=str(exc))
