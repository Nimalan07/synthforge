from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
from urllib.request import urlopen

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_no_conflicting_csp_headers_in_nginx_or_backend():
    nginx_conf = (REPO_ROOT / "infra" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    sec_headers = (REPO_ROOT / "backend" / "app" / "core" / "security_headers.py").read_text(
        encoding="utf-8"
    )
    assert "Content-Security-Policy" not in nginx_conf
    assert "Content-Security-Policy" not in sec_headers


def test_nextjs_production_csp_headers_nonces_and_script_tags():
    standalone_server = FRONTEND_DIR / ".next" / "standalone" / "server.js"
    if not standalone_server.exists():
        pytest.fail("Next.js standalone server not found; run npm run build in frontend first")

    node_bin = shutil.which("node") or shutil.which("node.exe")
    if not node_bin:
        pytest.fail("Node.js runtime not found in PATH")

    static_src = FRONTEND_DIR / ".next" / "static"
    static_dst = standalone_server.parent / ".next" / "static"
    if static_src.exists() and not static_dst.exists():
        shutil.copytree(static_src, static_dst, dirs_exist_ok=True)

    port = _free_port()
    fe_env = os.environ.copy()
    fe_env.update({"PORT": str(port), "HOSTNAME": "127.0.0.1", "NODE_ENV": "production"})
    proc = subprocess.Popen(
        [node_bin, str(standalone_server)],
        cwd=str(standalone_server.parent),
        env=fe_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 20.0
        resp1 = None
        while time.monotonic() < deadline:
            try:
                resp1 = urlopen(f"http://127.0.0.1:{port}/login", timeout=2.0)
                if resp1.status == 200:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            pytest.fail("Next.js production server did not become ready in time")

        body1 = resp1.read().decode("utf-8")
        csp1 = resp1.headers.get("Content-Security-Policy", "")
        cache1 = resp1.headers.get("Cache-Control", "")

        with urlopen(f"http://127.0.0.1:{port}/login", timeout=5.0) as resp2:
            csp2 = resp2.headers.get("Content-Security-Policy", "")

        assert csp1, "Content-Security-Policy header missing"
        assert "no-store" in cache1.lower()

        for required in (
            "default-src 'self'",
            "object-src 'none'",
            "frame-ancestors 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "upgrade-insecure-requests",
            "https://fonts.googleapis.com",
            "https://fonts.gstatic.com",
        ):
            assert required in csp1

        assert "*" not in csp1
        assert "'unsafe-eval'" not in csp1

        script_match1 = re.search(r"script-src\s+([^;]+)", csp1)
        script_match2 = re.search(r"script-src\s+([^;]+)", csp2)
        assert script_match1 and script_match2
        script_dir1 = script_match1.group(1)
        assert "'unsafe-inline'" not in script_dir1
        assert "'strict-dynamic'" in script_dir1

        nonce1_m = re.search(r"'nonce-([^']+)'", script_dir1)
        nonce2_m = re.search(r"'nonce-([^']+)'", script_match2.group(1))
        assert nonce1_m and nonce2_m
        nonce1, nonce2 = nonce1_m.group(1), nonce2_m.group(1)
        assert nonce1 != nonce2, "CSP nonce must be unique per request"

        script_tags = re.findall(r"<script\b[^>]*>", body1)
        assert len(script_tags) > 0
        for tag in script_tags:
            assert f'nonce="{nonce1}"' in tag, f"Script tag missing matching nonce: {tag}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
