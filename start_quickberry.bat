@echo off
title Quick Berry server
cd /d "%~dp0"

rem If the server is already running, just open the browser.
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    start http://localhost:8000
    exit /b
)

call .venv\Scripts\activate.bat

rem Open the browser after the speech model has had time to load.
start "" cmd /c "timeout /t 12 /nobreak >nul & start http://localhost:8000"

echo Starting Quick Berry... keep this window open while you use the site.
python -m uvicorn main:app --host 127.0.0.1 --port 8000
pause
