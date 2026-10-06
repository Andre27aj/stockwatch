@echo off
rem Lance le serveur StockWatch (appele par la tache planifiee "StockWatch" au demarrage de Windows).
cd /d "%~dp0backend"
if not exist "%~dp0logs" mkdir "%~dp0logs"
rem Rotation : au-dela de 10 Mo, le journal est renomme (une seule archive gardee).
for %%F in ("%~dp0logs\server.log") do if %%~zF GTR 10485760 move /y "%%~fF" "%%~fF.1" >nul
"%~dp0backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 >> "%~dp0logs\server.log" 2>&1
