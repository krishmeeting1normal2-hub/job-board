@echo off
REM One-time setup: creates a private Python environment and installs what the portal needs.
cd /d "%~dp0"
python -m venv .venv || (echo Python not found. Install Python 3.12 from python.org and tick "Add python.exe to PATH". & pause & exit /b 1)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements-dev.txt
python -m jobboard check-excel
echo.
echo Setup finished. Next: see docs\SETUP.md Part 2 (test your links with: collect.bat --report-only).
pause
