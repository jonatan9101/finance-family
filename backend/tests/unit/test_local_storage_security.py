"""Unit tests for LocalStorageAdapter security, CORS explicit origins, and APP_ENV JWT auth hardening."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid
import jwt
import pytest
from backend.app.api.dependencies import validate_auth_startup_config
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    InvalidFileException,
)
from backend.app.bootstrap import build_container, set_container
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.app.infrastructure.storage.supabase_storage import SupabaseStorageAdapter
from backend.app.main import app, get_cors_allowed_origins
from backend.tests.asgi_client import DirectAsgiClient


def test_storage_supports_direct_signed_urls_flag(tmp_path: Path) -> None:
    local = LocalStorageAdapter(str(tmp_path / "uploads"))
    sb = SupabaseStorageAdapter(
        supabase_url="http://127.0.0.1:54321",
        service_role_key="test-key",
    )
    assert local.supports_direct_signed_urls is False
    assert sb.supports_direct_signed_urls is True


def test_local_storage_blocks_path_traversal_and_prefix_collision(tmp_path: Path) -> None:
    base_dir = tmp_path / "uploads"
    sibling_dir = tmp_path / "uploads_secret"
    sibling_dir.mkdir(parents=True, exist_ok=True)
    secret_file = sibling_dir / "leak.txt"
    secret_file.write_bytes(b"top-secret")

    adapter = LocalStorageAdapter(str(base_dir))
    saved_hh1 = adapter.save_file("hh-1", "recibo.png", b"PNGDATA", "image/png", subfolder="receipts")
    saved_hh10 = adapter.save_file("hh-10", "recibo.png", b"OTHERDATA", "image/png", subfolder="receipts")

    assert adapter.get_file(saved_hh1, household_id="hh-1") == b"PNGDATA"

    # Prefix collision hh-1 vs hh-10 must be rejected
    with pytest.raises(InvalidFileException, match="household"):
        adapter.get_file(saved_hh10, household_id="hh-1")

    # Classic path traversal and sibling directory collision must be rejected
    for malicious in (
        "../uploads_secret/leak.txt",
        "hh-1/../../uploads_secret/leak.txt",
        "/etc/passwd",
        "hh-1/file\x00.png",
        "only_one_segment.png",
    ):
        with pytest.raises(InvalidFileException):
            adapter.get_file(malicious)

    # Non-existent file inside household raises FileNotFoundStorageException
    with pytest.raises(FileNotFoundStorageException):
        adapter.get_file("hh-1/receipts/does_not_exist.png", household_id="hh-1")


def test_cors_allowed_origins_never_permits_wildcard(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000, *, https://app.example.com/")
    origins = get_cors_allowed_origins()
    assert "*" not in origins
    assert origins == ["http://localhost:3000", "https://app.example.com"]


def test_auth_production_rejects_x_user_id_default_and_unsigned_bearer(monkeypatch, tmp_path: Path) -> None:
    container = build_container(
        db_path=str(tmp_path / "prod_auth.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)

    jwt_secret = "production-secret-jwt-token-at-least-32-chars-long"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)

    # Startup fail-fast check in production without SUPABASE_JWT_SECRET
    with pytest.raises(RuntimeError, match="SUPABASE_JWT_SECRET"):
        validate_auth_startup_config()

    monkeypatch.setenv("SUPABASE_JWT_SECRET", jwt_secret)
    validate_auth_startup_config()

    # No headers -> 401 (no 'user-default' fallback in production)
    assert client.get("/api/households").status_code == 401
    # X-User-Id -> 401 in production
    assert client.get("/api/households", headers={"X-User-Id": "user-dev"}).status_code == 401
    # Unsigned / forged Bearer -> 401
    assert client.get("/api/households", headers={"Authorization": "Bearer raw-unsigned-id"}).status_code == 401

    # Valid HS256 JWT succeeds in production
    user_uuid = str(uuid.uuid4())
    valid_token = jwt.encode(
        {
            "sub": user_uuid,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        jwt_secret,
        algorithm="HS256",
    )
    res_ok = client.get("/api/households", headers={"Authorization": f"Bearer {valid_token}"})
    assert res_ok.status_code == 200


def test_auth_dev_rejects_unsigned_bearer_even_without_jwt_secret(monkeypatch, tmp_path: Path) -> None:
    container = build_container(
        db_path=str(tmp_path / "dev_auth.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    set_container(container)
    client = DirectAsgiClient(app)

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)

    # Unsigned Bearer must still be rejected with 401
    res_bearer = client.get("/api/households", headers={"Authorization": "Bearer spoofed-user"})
    assert res_bearer.status_code == 401

    # X-User-Id remains available in development/test
    res_dev = client.get("/api/households", headers={"X-User-Id": "user-dev"})
    assert res_dev.status_code == 200
