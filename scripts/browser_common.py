"""Shared helpers for the Playwright scripts: start a real server in a temp dir, and tear it down."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import httpx

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screens"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def server(interval: str = "0.05", autostart: str = "true") -> Iterator[tuple[str, Path]]:
    tmp = Path(tempfile.mkdtemp(prefix="aeromro-ui-"))
    port = free_port()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend"), "PORT": str(port), "HOST": "127.0.0.1", "SIM_FLIGHT_INTERVAL_S": interval,
           "SIM_AUTOSTART": autostart, "DATABASE_URL": f"sqlite:///{(tmp / 'app.db').as_posix()}", "ERP_DATABASE_URL": f"sqlite:///{(tmp / 'erp.db').as_posix()}",
           "CHECKPOINT_PATH": str(tmp / "ck.sqlite"), "WEIGHTS_DIR": os.environ.get("WEIGHTS_DIR", str(ROOT / "data" / "weights")),
           "FRONTEND_DIST": str(ROOT / "frontend" / "dist"), "ERP_WRITE_TOKEN": "", "REFINE_STEPS": "40", "LOG_LEVEL": "WARNING"}
    py = os.environ.get("AEROMRO_PYTHON") or str(ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))
    proc = subprocess.Popen([py, "-m", "app"], cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            try:
                if httpx.get(f"{base}/api/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if proc.poll() is not None:
                raise SystemExit("server exited during start-up:\n" + (proc.stdout.read() if proc.stdout else ""))
            time.sleep(0.5)
        else:
            raise SystemExit("server did not become healthy")
        yield base, tmp
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
