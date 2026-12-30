import logging
import os
from typing import Optional
import uuid
from fastapi import Depends, Header, HTTPException, status
import jwt
from jwt import InvalidTokenError
from backend.app.bootstrap import AppContainer, get_container
from backend.app.infrastructure.persistence.database import is_postgres_url


DEV_OR_TEST_ENVS = frozenset({"development", "test"})
security_logger = logging.getLogger("backend.app.security")


async def get_container_dep() -> AppContainer:
    """Dependency provider for application container."""
    return get_container()


def get_app_env() -> str:
    """Returns normalized application environment with fail-closed production default.

    When APP_ENV is unset:
    - Under pytest (PYTEST_CURRENT_TEST present), defaults to 'test'.
    - Outside pytest, defaults fail-closed to 'production' so omitted env vars
      never silently enable X-User-Id or 'user-default' bypasses.
    """
    raw = os.getenv("APP_ENV", "").strip().lower()
    if raw:
        return raw
    if os.getenv("PYTEST_CURRENT_TEST"):
        return "test"
    return "production"


def is_dev_or_test_env() -> bool:
    return get_app_env() in DEV_OR_TEST_ENVS


def validate_auth_startup_config() -> None:
    """Fails fast on startup if APP_ENV=production lacks SUPABASE_JWT_SECRET."""
    if not is_dev_or_test_env() and not os.getenv("SUPABASE_JWT_SECRET", "").strip():
        raise RuntimeError(
            "SUPABASE_JWT_SECRET es obligatorio cuando APP_ENV=production."
        )


def validate_production_infrastructure_config() -> None:
    """Fails fast on startup in production if PostgreSQL or Supabase Storage credentials are missing.

    Prevents silent fallback to unencrypted local SQLite or local disk uploads in production.
    """
    if is_dev_or_test_env():
        return
    if not is_postgres_url(os.getenv("DATABASE_URL", "").strip()):
        raise RuntimeError(
            "DATABASE_URL (PostgreSQL) es obligatorio cuando APP_ENV=production."
        )
    if not os.getenv("SUPABASE_URL", "").strip() or not os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip():
        raise RuntimeError(
            "SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY son obligatorios cuando APP_ENV=production."
        )


def normalize_user_id(raw_user_id: str, *, is_postgres: bool) -> str:
    """Normalizes a user identifier for the active database engine.

    In PostgreSQL mode (Supabase), household_members.user_id and auth.uid() are UUID columns.
    Valid UUID strings are preserved canonically; non-UUID local/dev identifiers
    (e.g. 'user-default', 'user-family-admin') are deterministically mapped with
    uuid.uuid5(uuid.NAMESPACE_DNS, user_id).
    """
    cleaned = raw_user_id.strip()
    if not is_postgres:
        return cleaned
    try:
        return str(uuid.UUID(cleaned))
    except ValueError:
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, cleaned))


def _extract_subject_from_jwt(token: str, jwt_secret: str) -> str:
    expected_aud = os.getenv("SUPABASE_JWT_AUDIENCE", "").strip()
    expected_iss = os.getenv("SUPABASE_JWT_ISSUER", "").strip()

    decode_kwargs = {
        "algorithms": ["HS256"],
        "options": {
            "verify_aud": bool(expected_aud),
            "verify_iss": bool(expected_iss),
            "require": ["sub", "exp"],
        },
    }
    if expected_aud:
        decode_kwargs["audience"] = expected_aud
    if expected_iss:
        decode_kwargs["issuer"] = expected_iss

    try:
        payload = jwt.decode(token, jwt_secret, **decode_kwargs)
    except InvalidTokenError as exc:
        security_logger.warning("JWT validation failed reason=%s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación inválido o expirado.",
        ) from exc

    # Reject non-authenticated audiences or anon service roles even if signed with the same secret
    aud_claim = payload.get("aud")
    if aud_claim is not None:
        allowed_aud = expected_aud or "authenticated"
        valid_aud = (
            aud_claim == allowed_aud
            if isinstance(aud_claim, str)
            else isinstance(aud_claim, list) and allowed_aud in aud_claim
        )
        if not valid_aud:
            security_logger.warning("JWT rejected due to disallowed audience claim")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token de autenticación inválido o no autorizado.",
            )

    role_claim = payload.get("role")
    if isinstance(role_claim, str) and role_claim.strip().lower() == "anon":
        security_logger.warning("JWT rejected due to anon role claim")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere una sesión de usuario autenticada.",
        )

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str) or not sub.strip():
        security_logger.warning("JWT rejected due to missing or empty sub claim")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El token de autenticación no contiene un identificador 'sub' válido.",
        )
    return sub.strip()


async def get_current_user_id(
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
    authorization: Optional[str] = Header(None),
    container: AppContainer = Depends(get_container_dep),
) -> str:
    """Extracts and validates authenticated user_id from request headers.

    - Authorization: Bearer <jwt> ALWAYS requires a valid HS256 signature using
      SUPABASE_JWT_SECRET (unsigned Bearer tokens are never accepted).
    - In APP_ENV=production (and fail-closed default), valid Bearer JWT is mandatory;
      X-User-Id and 'user-default' are always rejected with 401 Unauthorized.
    - X-User-Id (with deterministic uuid5 mapping in PostgreSQL) and 'user-default'
      fallbacks are restricted exclusively to APP_ENV in ('development', 'test').
    """
    is_postgres = container.db.is_postgres
    jwt_secret = os.getenv("SUPABASE_JWT_SECRET", "").strip()

    if authorization is not None and authorization.strip():
        if not authorization.startswith("Bearer "):
            security_logger.warning("Auth rejected due to malformed Authorization scheme")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Encabezado de autenticación inválido.",
            )
        token = authorization[len("Bearer "):].strip()
        if not token:
            security_logger.warning("Auth rejected due to empty Bearer token")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token de autenticación vacío.",
            )
        if not jwt_secret:
            security_logger.warning("Auth rejected because SUPABASE_JWT_SECRET is not configured")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Autenticación no configurada para validar tokens.",
            )
        sub = _extract_subject_from_jwt(token, jwt_secret)
        return normalize_user_id(sub, is_postgres=is_postgres)

    if not is_dev_or_test_env():
        security_logger.warning("Auth rejected in production due to missing Bearer token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere iniciar sesión con un token válido.",
        )

    if x_user_id and x_user_id.strip():
        return normalize_user_id(x_user_id, is_postgres=is_postgres)

    return normalize_user_id("user-default", is_postgres=is_postgres)
