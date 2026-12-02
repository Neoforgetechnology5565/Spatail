@echo off
setlocal
cd /d "%~dp0"
title NeoForge Spatial Intelligence Studio
echo.
echo  NeoForge Spatial Intelligence Studio - Windows launcher
echo  ------------------------------------------------------

set "PY="
for %%V in (3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<(3,13) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo.
  echo  ERROR: Python 3.10, 3.11 or 3.12 was not found.
  echo  Install Python 3.12 from https://www.python.org/downloads/windows/
  echo  and tick "Add python.exe to PATH" in the installer, then run this file again.
  echo.
  pause
  exit /b 1
)
echo  Using: %PY%

if not exist ".venv\Scripts\python.exe" (
  echo  Creating the Python environment ^(first run only^)...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo  ERROR: could not create the virtual environment.
    pause
    exit /b 1
  )
)

if not exist ".venv\neoforge_installed.txt" (
  echo  Installing dependencies ^(first run: about 1-2 GB, several minutes, internet needed^)...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
  if errorlevel 1 (
    echo.
    echo  ERROR: dependency installation failed. Check your internet connection and run this file again.
    pause
    exit /b 1
  )
  echo ok> ".venv\neoforge_installed.txt"
)

set "NEOFORGE_SAMPLES=%cd%\samples"
set "NEOFORGE_FRONTEND=%cd%\frontend\dist"
set "PORT=8765"
echo.
echo  Starting NeoForge at http://127.0.0.1:%PORT%
echo  Your browser will open in a few seconds. Close this window to stop NeoForge.
echo.
start "" /b cmd /c "timeout /t 8 /nobreak >nul & start http://127.0.0.1:%PORT%"
cd backend
"..\.venv\Scripts\python.exe" -m neoforge %PORT%
echo.
echo  NeoForge stopped.
pause
