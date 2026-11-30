@echo off
REM Test one career page: try.bat https://careers.example.com/jobs
cd /d "%~dp0"
call .venv\Scripts\activate.bat || (echo Run setup.bat first. & pause & exit /b 1)
python -m jobboard try %1
pause
