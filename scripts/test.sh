#!/usr/bin/env sh
# Linux/macOS/Git Bash mirror of run_tests.bat. Add --e2e for the live-server smoke test.
cd "$(dirname "$0")/.."
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python.exe
[ -x "$PY" ] || { echo "[ERROR] run scripts/setup.sh first."; exit 1; }
export PYTHONPATH="$PWD/backend"
FAILED=0
echo "===== backend tests (pytest) ====="; "$PY" -m pytest || FAILED=1
echo "===== frontend tests (vitest) ====="; ( cd frontend && npm test ) || FAILED=1
if [ "${1:-}" = "--e2e" ]; then echo "===== live-server smoke test ====="; "$PY" scripts/smoke_e2e.py --webcrypto || FAILED=1; fi
[ "$FAILED" -eq 0 ] && echo "RESULT: all tests passed" || { echo "RESULT: FAILED"; exit 1; }
