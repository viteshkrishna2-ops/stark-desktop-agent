@echo off
setlocal
cd /d "%~dp0"
call build-draft.cmd || exit /b 1
set "fx=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
"%fx%\csc.exe" /nologo /main:DraftTest /target:exe /out:build\DraftTest.exe /reference:"%fx%\WPF\UIAutomationClient.dll" /reference:"%fx%\WPF\UIAutomationTypes.dll" /reference:"%fx%\WPF\WindowsBase.dll" /reference:System.Windows.Forms.dll DraftUI.cs tests\DraftTest.cs
if errorlevel 1 exit /b 1
build\DraftTest.exe
exit /b %errorlevel%
