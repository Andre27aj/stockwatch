@echo off
rem Lance le serveur StockWatch (appele par la tache planifiee "StockWatch" au demarrage de Windows).
cd /d "%~dp0backend"
if not exist "%~dp0logs" mkdir "%~dp0logs"
"%~dp0backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 >> "%~dp0logs\server.log" 2>&1
