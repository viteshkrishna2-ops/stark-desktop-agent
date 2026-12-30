@echo off
setlocal
cd /d "%~dp0"
call build-control.cmd || exit /b 1
"%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /out:build\ControlFixture.exe /reference:System.Windows.Forms.dll /reference:System.Drawing.dll tests\ControlFixture.cs || exit /b 1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\free-desktop-agent\.venv\Scripts\python.exe"
"%PY%" -B -u check_control.py
exit /b %errorlevel%
