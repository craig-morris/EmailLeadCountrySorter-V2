@echo off
setlocal
cd /d "%~dp0"
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Unable to install required packages.
  pause
  exit /b 1
)
python email_lead_sorter.py
if errorlevel 1 pause
