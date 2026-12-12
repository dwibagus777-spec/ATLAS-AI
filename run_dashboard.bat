@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment belum ada.
  echo Jalankan dulu di Command Prompt:
  echo   py -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  echo.
  pause
  exit /b 1
)

.venv\Scripts\python.exe run.py serve %*
echo.
echo Aplikasi dihentikan.
pause