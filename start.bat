@echo off
title CertIFIED — Course Automation
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found on PATH. Install Python 3.11+ and try again.
  pause
  exit /b 1
)
python -c "import flask, playwright, seleniumbase" >nul 2>nul
if errorlevel 1 (
  echo Installing dependencies (first run only)...
  python -m pip install -r requirements.txt
)
echo Starting CertIFIED at http://127.0.0.1:8765
python main.py
pause