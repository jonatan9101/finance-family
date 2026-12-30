import logging
from typing import NoReturn
from fastapi import HTTPException
from backend.app.application.ports.ai_exceptions import (
    AIException,
    LLMAuthenticationException,
    LLMRateLimitException,
    LLMTimeoutException,
)


logger = logging.getLogger(__name__)


def raise_ai_http_exception(exc: AIException, *, context: str = "operación") -> NoReturn:
    """Maps AI provider/embedding exceptions to consistent, jargon-free HTTP 429/401/504/502 responses."""
    if isinstance(exc, LLMRateLimitException):
        raise HTTPException(
            status_code=429,
            detail="El servicio alcanzó temporalmente su límite de solicitudes. Intenta nuevamente en unos segundos.",
        ) from exc
    if isinstance(exc, LLMAuthenticationException):
        raise HTTPException(
            status_code=401,
            detail=f"El servicio de {context} no está disponible por un problema de configuración.",
        ) from exc
    if isinstance(exc, LLMTimeoutException):
        raise HTTPException(
            status_code=504,
            detail=f"La {context} tardó demasiado en responder. Intenta nuevamente.",
        ) from exc
    logger.warning("AI provider failure during %s: %s", context, exc.__class__.__name__)
    raise HTTPException(
        status_code=502,
        detail=f"No fue posible completar la {context} en este momento. Intenta nuevamente más tarde.",
    ) from exc
