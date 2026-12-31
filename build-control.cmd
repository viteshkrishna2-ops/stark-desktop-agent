@echo off
setlocal
cd /d "%~dp0"
set "fx=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
set "md=%SystemRoot%\System32\WinMetadata"
if not exist build mkdir build
"%fx%\csc.exe" /nologo /target:exe /platform:x64 /main:ControlUI /out:build\ControlUI.exe /reference:System.Web.Extensions.dll /reference:System.Drawing.dll /reference:"%fx%\WPF\UIAutomationClient.dll" /reference:"%fx%\WPF\UIAutomationTypes.dll" /reference:"%fx%\WPF\WindowsBase.dll" /reference:"%fx%\System.Runtime.WindowsRuntime.dll" /reference:"%fx%\System.Runtime.InteropServices.WindowsRuntime.dll" /reference:"%fx%\System.Runtime.dll" /reference:"%md%\Windows.Foundation.winmd" /reference:"%md%\Windows.Globalization.winmd" /reference:"%md%\Windows.Data.winmd" /reference:"%md%\Windows.Media.winmd" /reference:"%md%\Windows.Graphics.winmd" /reference:"%md%\Windows.Storage.winmd" ControlUI.cs ControlGoals.cs
exit /b %errorlevel%
