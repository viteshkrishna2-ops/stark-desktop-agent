@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\free-desktop-agent\.venv\Scripts\python.exe"
if /i "%~1"=="--disposable" (
    "%PY%" -B -u unified.py --disposable
    if errorlevel 1 exit /b 1
    exit /b 0
)
if /i "%~1"=="--check-keys" (
    "%PY%" -B -u unified.py --check-keys
    if errorlevel 1 exit /b 1
    exit /b 0
)
if /i "%~1"=="--check" (
    "%PY%" -B unified.py --check
    if errorlevel 1 exit /b 1
    exit /b 0
)
"%PY%" unified.py
if errorlevel 1 pause
