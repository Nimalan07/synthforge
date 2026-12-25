from contextlib import contextmanager
import mimetypes
from pathlib import Path
import re
import tempfile
from typing import Iterator

import httpx

from app.core.config import settings
from app.storage.base import validate_storage_key

_SAFE_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,62}$")


class SupabaseStorage:
    """Server-side Supabase Storage REST adapter using httpx with guaranteed /tmp cleanup."""

    def __init__(
        self,
        *,
        supabase_url: str | None = None,
        service_role_key: str | None = None,
        bucket: str | None = None,
        timeout_seconds: float | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        raw_url = (supabase_url if supabase_url is not None else settings.SUPABASE_URL).strip().rstrip("/")
        raw_key = (
            service_role_key
            if service_role_key is not None
            else settings.SUPABASE_SERVICE_ROLE_KEY
        ).strip()
        raw_bucket = (
            bucket if bucket is not None else settings.SUPABASE_STORAGE_BUCKET
        ).strip()
        timeout = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(settings.SUPABASE_STORAGE_TIMEOUT_SECONDS)
        )

        if not raw_url or not raw_key or not raw_bucket:
            raise ValueError("Supabase Storage requires SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_STORAGE_BUCKET")
        if not _SAFE_BUCKET_RE.fullmatch(raw_bucket):
            raise ValueError("Invalid Supabase Storage bucket name")
        if timeout <= 0:
            raise ValueError("Supabase Storage timeout must be > 0")

        self._base_url = raw_url
        self._service_role_key = raw_key
        self._bucket = raw_bucket
        self._timeout = timeout
        self._client = client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def _object_url(self, storage_key: str) -> str:
        safe_key = validate_storage_key(storage_key)
        return f"{self._base_url}/storage/v1/object/{self._bucket}/{safe_key}"

    @contextmanager
    def _http_client(self) -> Iterator[httpx.Client]:
        if self._client is not None:
            yield self._client
            return
        with httpx.Client(timeout=self._timeout) as client:
            yield client

    def save(self, file_path: Path, storage_key: str) -> str:
        safe_key = validate_storage_key(storage_key)
        url = self._object_url(safe_key)
        content_type = mimetypes.guess_type(safe_key)[0] or "application/octet-stream"
        data = Path(file_path).read_bytes()

        try:
            with self._http_client() as client:
                response = client.post(
                    url,
                    content=data,
                    headers=self._headers(
                        {
                            "Content-Type": content_type,
                            "x-upsert": "true",
                        }
                    ),
                )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Supabase Storage upload timed out") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError("Supabase Storage upload failed") from exc

        if response.status_code not in {200, 201}:
            raise RuntimeError(f"Supabase Storage upload failed with status {response.status_code}")

        Path(file_path).unlink(missing_ok=True)
        return safe_key

    def read_bytes(self, storage_key: str) -> bytes:
        url = self._object_url(storage_key)
        try:
            with self._http_client() as client:
                response = client.get(url, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise RuntimeError("Supabase Storage download timed out") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError("Supabase Storage download failed") from exc

        if response.status_code == 404:
            raise FileNotFoundError(f"Object not found: {storage_key}")
        if response.status_code != 200:
            raise RuntimeError(f"Supabase Storage download failed with status {response.status_code}")
        return response.content

    def exists(self, storage_key: str) -> bool:
        url = self._object_url(storage_key)
        try:
            with self._http_client() as client:
                response = client.head(url, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise RuntimeError("Supabase Storage existence check timed out") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError("Supabase Storage existence check failed") from exc

        if response.status_code == 200:
            return True
        if response.status_code in {400, 404}:
            return False
        raise RuntimeError(f"Supabase Storage existence check failed with status {response.status_code}")

    def delete(self, storage_key: str) -> None:
        url = self._object_url(storage_key)
        try:
            with self._http_client() as client:
                response = client.delete(url, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise RuntimeError("Supabase Storage delete timed out") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError("Supabase Storage delete failed") from exc

        if response.status_code in {200, 204, 404}:
            return
        if response.status_code == 400:
            # Supabase Storage returns HTTP 400 with statusCode "404" / "not_found" for missing keys.
            body_text = response.text.lower()
            if "not_found" in body_text or "not found" in body_text or '"statuscode":"404"' in body_text:
                return
        raise RuntimeError(f"Supabase Storage delete failed with status {response.status_code}")

    @contextmanager
    def open_local_path(self, storage_key: str) -> Iterator[Path]:
        safe_key = validate_storage_key(storage_key)
        payload = self.read_bytes(safe_key)
        suffix = Path(safe_key).suffix
        with tempfile.TemporaryDirectory(prefix="synthforge_sb_") as tmp_dir:
            tmp_path = Path(tmp_dir) / f"artifact{suffix}"
            tmp_path.write_bytes(payload)
            yield tmp_path
