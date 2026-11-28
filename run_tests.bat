@echo off
rem Run the full test suite: backend (pytest) + frontend (vitest). Add --e2e to also run the live-server smoke test.
setlocal EnableExtensions
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :nosetup
set "PY=%CD%\.venv\Scripts\python.exe"
set "PYTHONPATH=%CD%\backend"
set "FAILED=0"

echo ===== backend tests (pytest) =====
"%PY%" -m pytest
if errorlevel 1 set "FAILED=1"

echo.
echo ===== frontend tests (vitest) =====
pushd frontend
call npm test
if errorlevel 1 set "FAILED=1"
popd

if /i "%~1"=="--e2e" (
  echo.
  echo ===== live-server smoke test =====
  "%PY%" scripts\smoke_e2e.py --webcrypto
  if errorlevel 1 set "FAILED=1"
)

echo.
if "%FAILED%"=="1" (echo RESULT: FAILED & exit /b 1)
echo RESULT: all tests passed
exit /b 0

:nosetup
echo [ERROR] Run setup.bat first.
exit /b 1
