@echo off
rem Lance WACEPAY : API backend sur le port 8001 et interface sur le port 3000.
cd /d %~dp0

if exist backend\.venv\Scripts\python.exe (
    set "PY=backend\.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

start "WACEPAY API" cmd /k "cd /d %~dp0backend && %PY% -m uvicorn app.main:app --reload --port 8001"
timeout /t 2 >nul
start "WACEPAY Web" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo WACEPAY demarre :
echo   Interface : http://localhost:3000
echo   API       : http://localhost:8001/docs
echo.
