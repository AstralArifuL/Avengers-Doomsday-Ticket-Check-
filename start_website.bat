@echo off
cd /d "%~dp0"

echo Starting monitor server...
start "Monitor Server" cmd /k python app.py

timeout /t 6 /nobreak >nul

echo Starting public link...
start "Public Link" cmd /k cloudflared tunnel --url http://localhost:8000

echo.
echo Look at the "Public Link" window for a link like:
echo   https://something.trycloudflare.com
echo Open that link on your phone or any device.
pause
