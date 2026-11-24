from fastapi import APIRouter, Depends, Response, status
from backend.app.api.dependencies import get_container_dep
from backend.app.bootstrap import AppContainer

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "finance_family_backend"}


@router.get("/ready")
async def readiness(container: AppContainer = Depends(get_container_dep)) -> dict:
    try:
        conn = container.db.get_connection()
        conn.execute("SELECT 1;").fetchone()
        return {"status": "ready", "database": "connected"}
    except Exception as e:
        return Response(content={"status": "not_ready", "error": str(e)}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
