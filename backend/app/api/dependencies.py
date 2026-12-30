import os
from typing import Optional
import uuid
from fastapi import Depends, Header, HTTPException, status
import jwt
from jwt import InvalidTokenError
from backend.app.bootstrap import AppContainer, get_container


DEV_OR_TEST_ENVS = frozenset({"development", "test"})


async def get_container_dep() -> AppContainer:
    """Dependency provider for application container."""
    return get_container()


def get_app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower() or "development"


def is_dev_or_test_env() -> bool:
    return get_app_env() in DEV_OR_TEST_ENVS


def validate_auth_startup_config() -> None:
    """Fails fast on startup if APP_ENV=production lacks SUPABASE_JWT_SECRET."""
    if not is_dev_or_test_env() and not os.getenv("SUPABASE_JWT_SECRET", "").strip():
        raise RuntimeError(
            "SUPABASE_JWT_SECRET es obligatorio cuando APP_ENV=production."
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
    try:
        payload = jwt.decode(
            token,
            jwt_secret,
            algorithms=["HS256"],
            options={"verify_aud": False, "require": ["sub", "exp"]},
        )
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación inválido o expirado.",
        ) from exc

    sub = payload.get("sub")
    if not sub or not isinstance(sub, str) or not sub.strip():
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
    - In APP_ENV=production (or any non-dev/test env), valid Bearer JWT is mandatory;
      X-User-Id and 'user-default' are always rejected with 401 Unauthorized.
    - X-User-Id (with deterministic uuid5 mapping in PostgreSQL) and 'user-default'
      fallbacks are restricted exclusively to APP_ENV in ('development', 'test').
    """
    is_postgres = container.db.is_postgres
    jwt_secret = os.getenv("SUPABASE_JWT_SECRET", "").strip()

    if authorization is not None and authorization.strip():
        if not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Encabezado de autenticación inválido.",
            )
        token = authorization[len("Bearer "):].strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token de autenticación vacío.",
            )
        if not jwt_secret:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Autenticación no configurada para validar tokens.",
            )
        sub = _extract_subject_from_jwt(token, jwt_secret)
        return normalize_user_id(sub, is_postgres=is_postgres)

    if not is_dev_or_test_env():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere iniciar sesión con un token válido.",
        )

    if x_user_id and x_user_id.strip():
        return normalize_user_id(x_user_id, is_postgres=is_postgres)

    return normalize_user_id("user-default", is_postgres=is_postgres)
