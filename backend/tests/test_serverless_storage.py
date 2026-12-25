from pathlib import Path

import httpx
import pytest

from app.core.config import Settings, settings
from app.storage import (
    LocalStorageAdapter,
    StorageBackend,
    SupabaseStorage,
    get_storage_backend,
    validate_storage_key,
)


def _make_mock_supabase(handler, *, service_role_key="sb-secret-service-role-key-xyz"):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, timeout=5.0)
    return SupabaseStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key=service_role_key,
        bucket="synthforge-artifacts",
        timeout_seconds=5.0,
        client=client,
    ), client


def test_factory_selects_local_by_default_and_preserves_operations(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))

    backend = get_storage_backend()
    assert isinstance(backend, LocalStorageAdapter)
    assert isinstance(backend, StorageBackend)

    src = tmp_path / "upload.csv"
    src.write_bytes(b"a,b\n1,2\n")
    key = backend.save(src, "datasets/test-local.csv")
    assert key == "datasets/test-local.csv"
    assert not src.exists()
    assert backend.exists(key) is True
    assert backend.read_bytes(key) == b"a,b\n1,2\n"

    with backend.open_local_path(key) as local_path:
        assert local_path.is_file()
        assert local_path.read_bytes() == b"a,b\n1,2\n"

    assert backend.exists(key) is True
    backend.delete(key)
    assert backend.exists(key) is False


def test_factory_selects_supabase_when_configured_and_validates_settings(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "sb-secret-service-role-key-xyz")
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "synthforge-artifacts")

    backend = get_storage_backend()
    assert isinstance(backend, SupabaseStorage)
    assert isinstance(backend, StorageBackend)

    secret = "sb-super-secret-role-key-999"
    with pytest.raises(ValueError) as exc_info:
        Settings(
            _env_file=None,
            STORAGE_BACKEND="supabase",
            SUPABASE_URL="not-a-url",
            SUPABASE_SERVICE_ROLE_KEY=secret,
        )
    assert secret not in str(exc_info.value)

    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            STORAGE_BACKEND="supabase",
            SUPABASE_URL="https://demo-project.supabase.co",
            SUPABASE_SERVICE_ROLE_KEY="",
        )


def test_supabase_upload_download_exists_and_idempotent_delete(tmp_path):
    store: dict[str, bytes] = {}
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization", ""))
        path = request.url.path
        prefix = "/storage/v1/object/synthforge-artifacts/"
        assert path.startswith(prefix)
        key = path[len(prefix):]

        if request.method == "POST":
            store[key] = request.content
            return httpx.Response(200, json={"Key": f"synthforge-artifacts/{key}"})
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404, json={"error": "not_found"})
            return httpx.Response(200, content=store[key])
        if request.method == "HEAD":
            return httpx.Response(200 if key in store else 404)
        if request.method == "DELETE":
            if key not in store:
                return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
            del store[key]
            return httpx.Response(200, json={"message": "Deleted"})
        return httpx.Response(405)

    adapter, client = _make_mock_supabase(handler)
    try:
        src = tmp_path / "sample.csv"
        src.write_bytes(b"col1,col2\n10,20\n")
        saved_key = adapter.save(src, "datasets/abc123.csv")
        assert saved_key == "datasets/abc123.csv"
        assert not src.exists()
        assert adapter.exists(saved_key) is True
        assert adapter.read_bytes(saved_key) == b"col1,col2\n10,20\n"
        adapter.delete(saved_key)
        assert adapter.exists(saved_key) is False
        # Idempotent delete on already-missing object
        adapter.delete(saved_key)
        assert all(h == "Bearer sb-secret-service-role-key-xyz" for h in seen_auth)
    finally:
        client.close()


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "../secret.csv",
        "datasets/../secret.csv",
        "/datasets/abs.csv",
        "datasets\\win.csv",
        "datasets/null\x00.csv",
        "datasets//double.csv",
        "orgs/123/private.csv",
        "users/admin/token.txt",
        "datasets/space name.csv",
    ],
)
def test_invalid_storage_keys_rejected(bad_key):
    with pytest.raises(ValueError):
        validate_storage_key(bad_key)

    adapter, client = _make_mock_supabase(lambda _req: httpx.Response(200))
    try:
        with pytest.raises(ValueError):
            adapter.read_bytes(bad_key)
        with pytest.raises(ValueError):
            adapter.delete(bad_key)
    finally:
        client.close()


def test_supabase_temp_file_cleanup_on_normal_and_exception_exit():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, content=b"x,y\n1,2\n")
        return httpx.Response(404)

    adapter, client = _make_mock_supabase(handler)
    try:
        observed_normal: Path | None = None
        with adapter.open_local_path("datasets/normal.csv") as p:
            observed_normal = p
            assert p.is_file()
            assert p.read_bytes() == b"x,y\n1,2\n"
        assert observed_normal is not None
        assert not observed_normal.exists()
        assert not observed_normal.parent.exists()

        observed_err: Path | None = None
        with pytest.raises(RuntimeError, match="boom"):
            with adapter.open_local_path("datasets/error.csv") as p:
                observed_err = p
                assert p.is_file()
                raise RuntimeError("boom")
        assert observed_err is not None
        assert not observed_err.exists()
        assert not observed_err.parent.exists()
    finally:
        client.close()


def test_supabase_http_errors_and_timeouts_do_not_leak_credentials(tmp_path):
    secret = "sb-secret-service-role-key-xyz"

    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timeout with {secret}")

    adapter_timeout, client_timeout = _make_mock_supabase(timeout_handler, service_role_key=secret)
    try:
        src = tmp_path / "t.csv"
        src.write_bytes(b"a\n1\n")
        with pytest.raises(RuntimeError, match="timed out") as exc_save:
            adapter_timeout.save(src, "datasets/t.csv")
        assert secret not in str(exc_save.value)

        with pytest.raises(RuntimeError, match="timed out") as exc_read:
            adapter_timeout.read_bytes("datasets/t.csv")
        assert secret not in str(exc_read.value)
    finally:
        client_timeout.close()

    def error_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"internal error {secret}")

    adapter_err, client_err = _make_mock_supabase(error_handler, service_role_key=secret)
    try:
        with pytest.raises(RuntimeError, match="status 500") as exc_del:
            adapter_err.delete("datasets/t.csv")
        assert secret not in str(exc_del.value)
    finally:
        client_err.close()
