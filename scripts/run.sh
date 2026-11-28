#!/usr/bin/env sh
# Linux/macOS/Git Bash mirror of run.bat.
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python.exe
[ -x "$PY" ] && [ -f frontend/dist/index.html ] && [ -f data/weights/LATEST.json ] || { echo "[ERROR] not set up yet: run scripts/setup.sh first."; exit 1; }
export PYTHONPATH="$PWD/backend"
if [ -z "${PORT:-}" ] && [ -f .env ]; then PORT=$(grep -i '^PORT=' .env | head -1 | cut -d= -f2 | tr -d ' \r'); fi
PORT=${PORT:-8000}; export PORT
echo "Starting AeroMRO-Orchestrator on http://127.0.0.1:$PORT (synthetic demo, not flight-certified). Ctrl+C to stop."
(
  i=0
  while [ $i -lt 180 ]; do
    if curl -fsS "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
      (xdg-open "http://127.0.0.1:$PORT" || open "http://127.0.0.1:$PORT" || start "http://127.0.0.1:$PORT") >/dev/null 2>&1; exit 0
    fi
    i=$((i+1)); sleep 1
  done
) &
"$PY" -m app
RC=$?
[ "$RC" -eq 2 ] && echo "Port $PORT is already in use. Stop the other program or set PORT=8010 (env or .env)."
exit $RC
