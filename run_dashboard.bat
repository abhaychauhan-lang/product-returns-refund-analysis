@echo off
cd /d "%~dp0"
echo Starting Product Returns ^& Refund Analysis Web Dashboard...
echo Open http://127.0.0.1:8000 in your browser.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" webapp\app.py
) else (
    python webapp\app.py
)
pause
