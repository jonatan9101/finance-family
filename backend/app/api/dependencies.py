from typing import Optional
from fastapi import Header, Request
from backend.app.bootstrap import AppContainer, get_container


async def get_container_dep() -> AppContainer:
    """Dependency provider for application container."""
    return get_container()


async def get_current_user_id(
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
    authorization: Optional[str] = Header(None),
) -> str:
    """Extracts authenticated user_id from headers.
    
    Supports Supabase Auth header or explicit X-User-Id.
    Defaults to 'user-default' for local development if not provided.
    """
    if x_user_id and x_user_id.strip():
        return x_user_id.strip()

    if authorization and authorization.startswith("Bearer "):
        token = authorization.split("Bearer ")[1].strip()
        # For local dev or mock, use token as user id if not empty
        if token:
            return token

    return "user-default"
