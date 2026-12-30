from contextlib import asynccontextmanager
import os
from typing import List
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from backend.app.api.dependencies import validate_auth_startup_config
from backend.app.api.routers import ai, channels, health, households, imports, movements
from backend.app.bootstrap import get_container
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    DomainException,
    InvariantViolationException,
)
from backend.app.infrastructure.messaging.log_security import configure_messaging_log_security

DEFAULT_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def get_cors_allowed_origins() -> List[str]:
    """Parses explicit CORS origins from CORS_ALLOWED_ORIGINS, never permitting wildcard '*'."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


@asynccontextmanager
async def lifespan(application: FastAPI):
    configure_messaging_log_security()
    validate_auth_startup_config()
    container = get_container()
    if container.telegram_polling_enabled:
        await container.telegram_polling_worker.start()
    try:
        yield
    finally:
        await container.telegram_polling_worker.stop()


app = FastAPI(
    title="Finance Family MVP",
    description="Backend API para gestión financiera familiar con extracción IA y RAG híbrido.",
    version="1.0.0",
    lifespan=lifespan,
)

# Explicit CORS configuration (never '*' with allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handlers
@app.exception_handler(InvariantViolationException)
async def invariant_violation_handler(request: Request, exc: InvariantViolationException):
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": str(exc), "error_type": "invariant_violation"},
    )


@app.exception_handler(ChannelAlreadyLinkedException)
async def channel_already_linked_handler(request: Request, exc: ChannelAlreadyLinkedException):
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": str(exc), "error_type": "channel_already_linked"},
    )


@app.exception_handler(DomainException)
async def domain_exception_handler(request: Request, exc: DomainException):
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": str(exc), "error_type": "domain_validation_error"},
    )


# Include Routers
app.include_router(health.router)
app.include_router(households.router)
app.include_router(channels.router)
app.include_router(imports.router)
app.include_router(movements.router)
app.include_router(ai.router)
