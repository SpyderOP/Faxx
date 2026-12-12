@echo off
cd /d "%~dp0"
echo Starting FAXX Backend at http://127.0.0.1:8000 ...
start "FAXX Backend" cmd /k "cd /d "%~dp0backend" && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
echo Starting FAXX Frontend at http://127.0.0.1:3000 ...
start "FAXX Frontend" cmd /k "cd /d "%~dp0frontend" && python serve_spa.py"
echo Open http://127.0.0.1:3000 in your browser.
pause
