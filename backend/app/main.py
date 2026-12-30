from contextlib import asynccontextmanager
import os
from typing import List
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from backend.app.api.dependencies import (
    is_dev_or_test_env,
    validate_auth_startup_config,
    validate_production_infrastructure_config,
)
from backend.app.api.routers import ai, channels, health, households, imports, movements
from backend.app.bootstrap import _load_backend_dotenv, get_container
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    DomainException,
    InvariantViolationException,
)
from backend.app.infrastructure.messaging.log_security import configure_messaging_log_security

DEFAULT_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
ALLOWED_CORS_METHODS = ["GET", "POST", "PATCH", "DELETE", "OPTIONS"]
ALLOWED_CORS_HEADERS_PROD = ["Authorization", "Content-Type"]
ALLOWED_CORS_HEADERS_DEV = ["Authorization", "Content-Type", "X-User-Id"]
_DOCS_PATHS = frozenset({"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"})


def get_cors_allowed_origins() -> List[str]:
    """Parses explicit CORS origins from CORS_ALLOWED_ORIGINS, never permitting wildcard '*'."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


def get_cors_allowed_headers() -> List[str]:
    """Restricts allowed CORS headers; X-User-Id is omitted outside development/test."""
    return list(ALLOWED_CORS_HEADERS_DEV if is_dev_or_test_env() else ALLOWED_CORS_HEADERS_PROD)


@asynccontextmanager
async def lifespan(application: FastAPI):
    configure_messaging_log_security()
    _load_backend_dotenv()
    validate_auth_startup_config()
    validate_production_infrastructure_config()
    container = get_container()
    if container.telegram_polling_enabled:
        await container.telegram_polling_worker.start()
    try:
        yield
    finally:
        await container.telegram_polling_worker.stop()


# Load backend/.env before evaluating initial OpenAPI visibility so local dev keeps /docs
_load_backend_dotenv()
_enable_docs = is_dev_or_test_env()

app = FastAPI(
    title="Finance Family MVP",
    description="Backend API para gestión financiera familiar con extracción IA y RAG híbrido.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _enable_docs else None,
    redoc_url="/redoc" if _enable_docs else None,
    openapi_url="/openapi.json" if _enable_docs else None,
)


class SecurityHeadersMiddleware:
    """Pure ASGI middleware applying OWASP HTTP defensive headers, body-size limits, and prod OpenAPI hiding."""

    MAX_JSON_BODY_BYTES = 2 * 1024 * 1024  # 2 MB for non-upload API requests
    MAX_WHATSAPP_BODY_BYTES = 5 * 1024 * 1024 + 64 * 1024  # 5 MB + multipart overhead
    MAX_RECEIPT_BODY_BYTES = 10 * 1024 * 1024 + 64 * 1024  # 10 MB + multipart overhead

    def __init__(self, asgi_app) -> None:
        self.app = asgi_app

    @classmethod
    def _body_limit_for_path(cls, path: str) -> int:
        if path.endswith("/imports/receipt"):
            return cls.MAX_RECEIPT_BODY_BYTES
        if path.endswith("/imports/whatsapp"):
            return cls.MAX_WHATSAPP_BODY_BYTES
        return cls.MAX_JSON_BODY_BYTES

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not is_dev_or_test_env() and path in _DOCS_PATHS:
            response = JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={"detail": "Not Found"},
            )
            await response(scope, receive, send)
            return

        raw_req_headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        is_https = (
            not is_dev_or_test_env()
            or raw_req_headers.get("x-forwarded-proto", "").lower() == "https"
        )

        # Enforce hard body-size ceiling BEFORE multipart/JSON parsing (OWASP API4 DoS defense)
        body_limit = self._body_limit_for_path(path)
        content_length_raw = raw_req_headers.get("content-length")
        if content_length_raw is not None:
            try:
                if int(content_length_raw) > body_limit:
                    resp_413 = JSONResponse(
                        status_code=getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413),
                        content={"detail": "El tamaño de la solicitud supera el límite máximo permitido."},
                    )
                    await resp_413(scope, receive, send)
                    return
            except ValueError:
                pass

        async def send_with_security_headers(message):
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.decode("latin-1").lower() for k, _ in headers}

                def _add(name: str, value: str) -> None:
                    if name.lower() not in existing:
                        headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))
                        existing.add(name.lower())

                _add("x-content-type-options", "nosniff")
                _add("x-frame-options", "DENY")
                _add("referrer-policy", "no-referrer")
                _add("permissions-policy", "camera=(), microphone=(), geolocation=()")
                if path not in _DOCS_PATHS:
                    _add("content-security-policy", "default-src 'none'; frame-ancestors 'none'")
                if is_https:
                    _add("strict-transport-security", "max-age=31536000; includeSubDomains")

                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


app.add_middleware(SecurityHeadersMiddleware)


# Explicit CORS configuration (never '*' with allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=True,
    allow_methods=ALLOWED_CORS_METHODS,
    allow_headers=get_cors_allowed_headers(),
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
