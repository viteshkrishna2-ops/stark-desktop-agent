@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\free-desktop-agent\.venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Set up the virtual environment using README.md.
 pause
 exit /b 1
)
"%PY%" app.py %1
if errorlevel 1 pause
