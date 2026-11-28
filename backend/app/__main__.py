"""python -m app  ->  start the server (exit code 2 with a friendly message if the port is busy)."""
from __future__ import annotations

import socket
import sys

import uvicorn

from .config import get_settings


def main() -> int:
    s = get_settings()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        if sock.connect_ex((s.host if s.host != "0.0.0.0" else "127.0.0.1", s.port)) == 0:
            print(f"ERROR: port {s.port} on {s.host} is already in use.\n"
                  f"  Stop the other program, or choose another port: set PORT=8010 in .env (or the environment).",
                  file=sys.stderr)
            return 2
    from .main import create_app
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_level=s.log_level.lower())
    return 0


if __name__ == "__main__":
    sys.exit(main())
