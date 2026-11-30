@echo off
REM Collects jobs from every career link, saves them and prepares every candidate's board (20-40 minutes).
REM   collect.bat --report-only   only check the links, save nothing
REM   collect.bat --limit 30      quick test with the first 30 links
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Run setup.bat first. & pause & exit /b 1)
python -m jobboard collect %*
echo.
pause
