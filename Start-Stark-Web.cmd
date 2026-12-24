@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\free-desktop-agent\.venv\Scripts\python.exe"
"%PY%" web_app.py
if errorlevel 1 pause
