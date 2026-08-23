@echo off
cd /d "%~dp0"

backend\venv-rocm714\Scripts\python.exe tools\studio\app.py

pause