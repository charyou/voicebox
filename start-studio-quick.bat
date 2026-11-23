@echo off
setlocal
cd /d "%~dp0"
title Voicebox Studio (Quick Test)

set "PY=backend\venv-rocm714\Scripts\python.exe"
if not exist "%PY%" (
    echo [FEHLER] %PY% nicht gefunden.
    pause
    exit /b 1
)

rem Saubere Umgebung: kein altes venv per PYTHONPATH einschleppen
set "PYTHONPATH="
set "PYTHONHOME="

rem Haengende Prozesse von vorherigen Laeufen beenden (Studio 7860, Backend 17493)
for %%P in (7860 17493) do (
    for /f "tokens=5" %%I in ('netstat -ano ^| findstr /r /c:":%%P .*LISTENING"') do (
        echo Beende alten Prozess auf Port %%P ^(PID %%I^)
        taskkill /PID %%I /F >nul 2>&1
    )
)

rem Browser oeffnen, sobald Studio auf Port 7860 antwortet (max. 90 s)
start "" /b powershell -NoProfile -Command "for($i=0;$i -lt 90;$i++){try{(New-Object Net.Sockets.TcpClient('127.0.0.1',7860)).Close();Start-Process 'http://localhost:7860/';break}catch{Start-Sleep 1}}"

echo Starte Voicebox Studio ... (Fenster offen lassen, Strg+C zum Beenden)
"%PY%" tools\studio\app.py

pause
