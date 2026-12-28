# Optional per-user shortcut. Does not change installed packages or Windows startup.
$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (!(Test-Path -LiteralPath $python)) {
    $python = Join-Path $PSScriptRoot "..\free-desktop-agent\.venv\Scripts\pythonw.exe"
}
$python = (Resolve-Path -LiteralPath $python).Path
$entry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "Start-Stark-Unified.cmd")).Path
if (Get-Process -Name python,pythonw,Stark* -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowTitle -like "Stark*" -or $_.ProcessName -like "Stark*" }) {
    throw "Close Stark before updating."
}
$link = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "Stark.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
if ((Test-Path -LiteralPath $link) -and ($shortcut.TargetPath -ne $entry -or $shortcut.Arguments)) {
    throw "Existing Stark shortcut points elsewhere. Preserved."
}
$shortcut.TargetPath = $entry
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.WindowStyle = 7
$shortcut.Description = "Plan and review a local Stark task"
$shortcut.Save()
if ($shell.CreateShortcut($link).TargetPath -ne $entry) { throw "Shortcut verification failed." }
Write-Output $link
