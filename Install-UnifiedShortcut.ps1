# Optional per-user shortcut. Does not change installed packages or Windows startup.
$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (!(Test-Path -LiteralPath $python)) {
    $python = Join-Path $PSScriptRoot "..\free-desktop-agent\.venv\Scripts\pythonw.exe"
}
$python = (Resolve-Path -LiteralPath $python).Path
$entry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "unified.py")).Path
$link = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "Stark - Unified Preview.lnk"
if (Test-Path -LiteralPath $link) { throw "Existing shortcut preserved. Use Start-Stark-Unified.cmd." }
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $python
$shortcut.Arguments = '"' + $entry + '"'
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.Description = "Plan and review a local Stark task"
$shortcut.Save()
Write-Output $link
