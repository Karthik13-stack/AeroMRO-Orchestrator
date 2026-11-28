#!/usr/bin/env sh
# Linux/macOS/Git Bash mirror of setup.bat. Idempotent. SYNTHETIC DEMO, not flight-certified.
set -eu
cd "$(dirname "$0")/.."

echo "AeroMRO-Orchestrator setup (synthetic demo, not flight-certified)"
command -v python3 >/dev/null 2>&1 && PYBIN=python3 || { command -v python >/dev/null 2>&1 && PYBIN=python || { echo "[ERROR] Python 3.11+ not found on PATH."; exit 1; }; }
"$PYBIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "[ERROR] $("$PYBIN" --version) found, but Python 3.11 or newer is required."; exit 1; }
command -v node >/dev/null 2>&1 || { echo "[ERROR] Node 20+ not found on PATH."; exit 1; }
NODEMAJOR=$(node -v | sed 's/^v//; s/\..*//')
[ "$NODEMAJOR" -ge 20 ] || { echo "[ERROR] Node $(node -v) found, but Node 20 or newer is required."; exit 1; }

if [ ! -x .venv/bin/python ] && [ ! -x .venv/Scripts/python.exe ]; then echo "[..] creating .venv"; "$PYBIN" -m venv .venv; fi
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python.exe

echo "[..] installing backend dependencies"
"$PY" -m pip install --disable-pip-version-check --quiet --upgrade pip
"$PY" -m pip install --disable-pip-version-check --quiet -r backend/requirements-dev.txt

if ! "$PY" -c "import torch" >/dev/null 2>&1; then
  echo "[..] installing CPU-only PyTorch"
  "$PY" -m pip install --disable-pip-version-check torch --index-url https://download.pytorch.org/whl/cpu \
    || { echo "[ERROR] could not install CPU PyTorch; install one into .venv and re-run."; exit 1; }
else
  echo "[ok] PyTorch already installed"
fi

echo "[..] building the frontend"
( cd frontend && npm install --no-audit --no-fund && npm run build )

echo "[..] initialising database, seeding data, training the digital twin if needed"
PYTHONPATH="$PWD/backend" "$PY" -m app.cli init

echo "Setup complete. Run: scripts/run.sh   |   Tests: scripts/test.sh"
