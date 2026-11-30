@echo off
REM Opens the portal in your browser at http://localhost:8000 . Close this window to stop it.
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Run setup.bat first. & pause & exit /b 1)
python -m jobboard serve
