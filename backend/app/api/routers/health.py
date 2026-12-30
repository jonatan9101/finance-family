from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from backend.app.api.dependencies import get_container_dep, is_dev_or_test_env
from backend.app.bootstrap import AppContainer

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "finance_family_backend"}


@router.get("/ready")
async def readiness(container: AppContainer = Depends(get_container_dep)):
    include_engine = is_dev_or_test_env()
    engine = container.db.engine
    try:
        if container.db.ping():
            payload = {"status": "ready", "database": "connected"}
            if include_engine:
                payload["engine"] = engine
            return payload
        payload = {"status": "not_ready", "database": "disconnected"}
        if include_engine:
            payload["engine"] = engine
        return JSONResponse(
            content=payload,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except Exception:
        payload = {"status": "not_ready", "database": "disconnected"}
        if include_engine:
            payload["engine"] = engine
        return JSONResponse(
            content=payload,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
