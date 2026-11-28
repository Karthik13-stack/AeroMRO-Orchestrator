@echo off
rem Start AeroMRO-Orchestrator (backend + telemetry simulator + the built frontend) and open the browser.
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" goto :nosetup
if not exist "frontend\dist\index.html" goto :nosetup
if not exist "data\weights\LATEST.json" goto :nosetup
set "PY=%CD%\.venv\Scripts\python.exe"
set "PYTHONPATH=%CD%\backend"

rem port: environment variable PORT wins, then PORT= in .env, then 8000
if not defined PORT (
  if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%a in (`findstr /b /i "PORT=" .env`) do set "PORT=%%b"
  )
)
if not defined PORT set "PORT=8000"
for /f "tokens=1" %%p in ("%PORT%") do set "PORT=%%p"

echo Starting AeroMRO-Orchestrator on http://127.0.0.1:%PORT%  (synthetic demo, not flight-certified)
echo Press Ctrl+C to stop.
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\open_when_ready.ps1" -Port %PORT%

"%PY%" -m app
set "RC=%ERRORLEVEL%"
if "%RC%"=="2" (
  echo.
  echo Port %PORT% is already in use. Close the other program, or pick another port:
  echo    set PORT=8010 ^&^& run.bat       or put PORT=8010 in a .env file
  exit /b 2
)
exit /b %RC%

:nosetup
echo [ERROR] The app is not set up yet. Run setup.bat first.
exit /b 1
