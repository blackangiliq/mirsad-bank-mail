@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 exit /b 1
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt pyinstaller==6.20.0
if errorlevel 1 exit /b 1
echo 1 > ".venv\mirsad-ready"
"%PY%" -m PyInstaller --noconfirm --onefile --name Mirsad --add-data "static;static" --add-data "examples/low.eml;examples" --add-data "examples/review.eml;examples" --add-data "examples/high.eml;examples" --add-data "training.csv;." app.py
if errorlevel 1 exit /b 1
echo Ready: dist\Mirsad.exe
