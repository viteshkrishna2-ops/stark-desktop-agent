@echo off
setlocal
cd /d "%~dp0"
call build-speech.cmd || exit /b 1
set "py=.venv\Scripts\python.exe"
"%py%" -m unittest discover -s tests || exit /b 1
"%py%" -m PyInstaller --windowed --onedir --name Stark --log-level WARN --add-binary "StarkSpeech.exe;." --exclude-module faster_whisper --exclude-module numpy --exclude-module sounddevice app.py || exit /b 1
"%py%" -c "import shutil; shutil.make_archive('build/package','zip','dist/Stark')" || exit /b 1
set "fx=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319"
"%fx%\csc.exe" /nologo /target:winexe /out:dist\StarkSetup.exe /resource:build\package.zip,package /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll /reference:System.Windows.Forms.dll /reference:Microsoft.CSharp.dll Installer.cs
exit /b %errorlevel%
