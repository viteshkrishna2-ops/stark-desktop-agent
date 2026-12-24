@echo off
setlocal
cd /d "%~dp0"
set "fx=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
if not exist build mkdir build
"%fx%\csc.exe" /nologo /target:exe /out:build\CalcUI.exe /reference:"%fx%\WPF\UIAutomationClient.dll" /reference:"%fx%\WPF\UIAutomationTypes.dll" /reference:"%fx%\WPF\WindowsBase.dll" CalcUI.cs
if errorlevel 1 exit /b 1
build\CalcUI.exe test
