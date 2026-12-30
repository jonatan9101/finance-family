from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from backend.app.api.dependencies import get_container_dep
from backend.app.bootstrap import AppContainer

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "finance_family_backend"}


@router.get("/ready")
async def readiness(container: AppContainer = Depends(get_container_dep)):
    engine = container.db.engine
    try:
        if container.db.ping():
            return {
                "status": "ready",
                "database": "connected",
                "engine": engine,
            }
        return JSONResponse(
            content={
                "status": "not_ready",
                "database": "disconnected",
                "engine": engine,
            },
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except Exception:
        return JSONResponse(
            content={
                "status": "not_ready",
                "database": "disconnected",
                "engine": engine,
            },
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
