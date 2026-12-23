@echo off
setlocal
cd /d "%~dp0"
set "fx=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
"%fx%\csc.exe" /nologo /target:exe /out:StarkSpeech.exe /reference:"%fx%\WPF\System.Speech.dll" Speech.cs
exit /b %errorlevel%
