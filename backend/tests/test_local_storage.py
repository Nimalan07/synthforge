"""Focused regression tests for LocalStorage security, EXDEV fallback, cleanup, and concurrency."""

from concurrent.futures import ThreadPoolExecutor
import errno
import os
from pathlib import Path
import shutil
import stat
import pytest

from app.storage.local import LocalStorage, STORAGE_FILE_MODE


@pytest.fixture()
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LocalStorage:
    root = tmp_path / "storage_root"
    monkeypatch.setattr("app.storage.local.settings.STORAGE_PATH", str(root))
    return LocalStorage()


def test_normal_save_sets_mode_before_replace_and_leaves_no_temp(
    isolated_storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src = tmp_path / "upload.csv"
    src.write_bytes(b"a,b\n1,2\n")

    events: list[tuple[str, int | None]] = []
    orig_chmod = os.chmod
    orig_replace = os.replace

    def spy_chmod(path, mode, *args, **kwargs):
        events.append(("chmod", mode))
        return orig_chmod(path, mode, *args, **kwargs)

    def spy_replace(s, d, *args, **kwargs):
        events.append(("replace", None))
        return orig_replace(s, d, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", spy_chmod)
    monkeypatch.setattr(os, "replace", spy_replace)

    key = isolated_storage.save(src, "datasets/sample.csv")
    dest = isolated_storage.get_path(key)
    assert dest.read_bytes() == b"a,b\n1,2\n"
    assert not src.exists()
    assert not list(dest.parent.glob(".tmp_*"))

    chmod_idx = next(i for i, e in enumerate(events) if e == ("chmod", STORAGE_FILE_MODE))
    replace_idx = next(i for i, e in enumerate(events) if e[0] == "replace")
    assert chmod_idx < replace_idx
    if os.name != "nt":
        assert stat.S_IMODE(dest.stat().st_mode) == STORAGE_FILE_MODE


def test_exdev_fallback_copies_to_dest_parent_chmods_before_replace(
    isolated_storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src = tmp_path / "cross_dev.parquet"
    src.write_bytes(b"PAR1_TEST_PAYLOAD")

    events: list[tuple[str, str]] = []
    orig_replace = os.replace
    orig_chmod = os.chmod
    replace_calls = 0

    def exdev_once_replace(s, d, *args, **kwargs):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 1:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        events.append(("final_replace", Path(s).parent.name))
        assert Path(s).parent == isolated_storage.get_path("synthetic/run1/out.parquet").parent
        return orig_replace(s, d, *args, **kwargs)

    def spy_chmod(path, mode, *args, **kwargs):
        if Path(path).name.startswith(".tmp_"):
            events.append(("tmp_chmod", oct(mode)))
        return orig_chmod(path, mode, *args, **kwargs)

    monkeypatch.setattr(os, "replace", exdev_once_replace)
    monkeypatch.setattr(os, "chmod", spy_chmod)

    key = isolated_storage.save(src, "synthetic/run1/out.parquet")
    dest = isolated_storage.get_path(key)
    assert dest.read_bytes() == b"PAR1_TEST_PAYLOAD"
    assert not src.exists()
    assert not list(dest.parent.glob(".tmp_*"))
    assert events == [("tmp_chmod", oct(STORAGE_FILE_MODE)), ("final_replace", "run1")]


@pytest.mark.parametrize("fail_stage", ["copyfile", "chmod_tmp", "final_replace"])
def test_exdev_failure_cleanup_preserves_existing_destination(
    isolated_storage: LocalStorage,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_stage: str,
):
    dest = isolated_storage.get_path("datasets/existing.csv")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b"ORIGINAL_DATA")

    src = tmp_path / "new_upload.csv"
    src.write_bytes(b"NEW_DATA")

    orig_replace = os.replace
    orig_chmod = os.chmod
    replace_calls = 0

    def mock_replace(s, d, *args, **kwargs):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 1:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        if fail_stage == "final_replace":
            raise OSError(errno.EIO, "Simulated replace failure")
        return orig_replace(s, d, *args, **kwargs)

    def mock_chmod(path, mode, *args, **kwargs):
        if fail_stage == "chmod_tmp" and Path(path).name.startswith(".tmp_"):
            raise PermissionError("Simulated chmod failure")
        return orig_chmod(path, mode, *args, **kwargs)

    def mock_copyfile(s, d, *args, **kwargs):
        if fail_stage == "copyfile":
            raise OSError(errno.ENOSPC, "Simulated disk full")
        return shutil.copyfile(s, d, *args, **kwargs)

    monkeypatch.setattr(os, "replace", mock_replace)
    monkeypatch.setattr(os, "chmod", mock_chmod)
    if fail_stage == "copyfile":
        monkeypatch.setattr("app.storage.local.shutil.copyfile", mock_copyfile)

    with pytest.raises((OSError, PermissionError)):
        isolated_storage.save(src, "datasets/existing.csv")

    assert dest.read_bytes() == b"ORIGINAL_DATA"
    assert not list(dest.parent.glob(".tmp_*"))


def test_path_traversal_and_invalid_keys_rejected(
    isolated_storage: LocalStorage, tmp_path: Path
):
    src = tmp_path / "ok.csv"
    src.write_bytes(b"x\n1\n")

    for bad_key in ("../escape.csv", "../../etc/passwd", ".", ""):
        with pytest.raises(ValueError, match="Invalid storage key"):
            isolated_storage.save(src, bad_key)
        with pytest.raises(ValueError, match="Invalid storage key"):
            isolated_storage.get_path(bad_key)

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    escape_link = isolated_storage.root / "symlink_escape.txt"
    try:
        escape_link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")
    with pytest.raises(ValueError, match="Invalid storage key"):
        isolated_storage.get_path("symlink_escape.txt")


def test_concurrent_saves_different_and_same_keys(
    isolated_storage: LocalStorage, tmp_path: Path
):
    def _save_item(idx: int, key: str) -> bytes:
        p = tmp_path / f"src_{idx}_{threading_id(idx)}.bin"
        payload = f"PAYLOAD-{idx:03d}-".encode("ascii") * 256
        p.write_bytes(payload)
        isolated_storage.save(p, key)
        return payload

    def threading_id(i: int) -> int:
        return i

    # Different keys concurrently
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_save_item, i, f"concurrent/k_{i}.bin") for i in range(8)]
        expected = [f.result() for f in futs]

    for i, exp in enumerate(expected):
        assert isolated_storage.get_path(f"concurrent/k_{i}.bin").read_bytes() == exp

    # Same key concurrently: last writer wins atomically without torn content or leftover temp files
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_save_item, 100 + i, "concurrent/shared.bin") for i in range(8)]
        valid_payloads = {f.result() for f in futs}

    shared_dest = isolated_storage.get_path("concurrent/shared.bin")
    assert shared_dest.read_bytes() in valid_payloads
    assert not list(shared_dest.parent.glob(".tmp_*"))
