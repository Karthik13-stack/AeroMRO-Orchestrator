@echo off
rem AeroMRO-Orchestrator setup. Safe to re-run: skips what is already done (venv, torch, DB seed, trained weights).
rem SYNTHETIC DEMO. Decision-support only. Not flight-certified.
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo  AeroMRO-Orchestrator setup  (synthetic demo, not flight-certified)
echo ============================================================

rem ---- 1. Python 3.11+
where python >nul 2>nul
if errorlevel 1 goto :nopython
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto :oldpython
for /f "delims=" %%v in ('python --version') do echo [ok] %%v

rem ---- 2. Node 20+
where node >nul 2>nul
if errorlevel 1 goto :nonode
for /f "tokens=1 delims=." %%a in ('node -v') do set "NODEMAJOR=%%a"
set "NODEMAJOR=%NODEMAJOR:v=%"
if %NODEMAJOR% LSS 20 goto :oldnode
for /f "delims=" %%v in ('node -v') do echo [ok] Node %%v
where npm >nul 2>nul
if errorlevel 1 goto :nonode

rem ---- 3. virtual environment
if not exist ".venv\Scripts\python.exe" (
  echo [..] creating virtual environment .venv
  python -m venv .venv
  if errorlevel 1 goto :fail
) else (
  echo [ok] virtual environment exists
)
set "PY=%CD%\.venv\Scripts\python.exe"

rem ---- 4. backend dependencies
echo [..] installing backend dependencies
"%PY%" -m pip install --disable-pip-version-check --quiet --upgrade pip
if errorlevel 1 goto :fail
"%PY%" -m pip install --disable-pip-version-check --quiet -r backend\requirements-dev.txt
if errorlevel 1 goto :fail

rem ---- 5. CPU-only PyTorch (only if "import torch" fails, which also makes re-runs fast)
"%PY%" -c "import torch" >nul 2>nul
if errorlevel 1 (
  echo [..] installing CPU-only PyTorch from download.pytorch.org
  "%PY%" -m pip install --disable-pip-version-check torch --index-url https://download.pytorch.org/whl/cpu
  if errorlevel 1 goto :torchfail
) else (
  echo [ok] PyTorch already installed
)

rem ---- 6. frontend: install and build the production bundle
echo [..] installing frontend dependencies
pushd frontend
call npm install --no-audit --no-fund
if errorlevel 1 (popd & goto :fail)
echo [..] building the frontend bundle
call npm run build
if errorlevel 1 (popd & goto :fail)
popd

rem ---- 7. database, seed data, digital-twin weights
set "PYTHONPATH=%CD%\backend"
echo [..] initialising database, seeding data, training the digital twin if needed
"%PY%" -m app.cli init
if errorlevel 1 goto :fail

echo.
echo ============================================================
echo  Setup complete.
echo    Start the app :  run.bat          (opens http://127.0.0.1:8000)
echo    Run the tests :  run_tests.bat
echo  Reminder: all data is synthetic; this is not flight-certified software.
echo ============================================================
exit /b 0

:nopython
echo [ERROR] Python was not found on PATH.
echo         Install Python 3.11 or newer from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then re-run setup.bat.
exit /b 1
:oldpython
for /f "delims=" %%v in ('python --version') do echo [ERROR] Found %%v, but Python 3.11 or newer is required.
exit /b 1
:nonode
echo [ERROR] Node.js and npm were not found on PATH.
echo         Install Node 20 or newer from https://nodejs.org/ and re-run setup.bat.
exit /b 1
:oldnode
for /f "delims=" %%v in ('node -v') do echo [ERROR] Found Node %%v, but Node 20 or newer is required.
exit /b 1
:torchfail
echo [ERROR] Could not install CPU PyTorch from https://download.pytorch.org/whl/cpu
echo         Behind a proxy or offline? Install a CPU PyTorch into .venv yourself, then re-run setup.bat:
echo           .venv\Scripts\python -m pip install torch
exit /b 1
:fail
echo.
echo [ERROR] Setup failed. Scroll up for the first error message, fix it, then re-run setup.bat (it is safe to re-run).
exit /b 1
