# Register the hidden MuMu farm at logon. Run once from an elevated shell.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$daemon = Join-Path $root "scripts\farm_daemon.py"
if (-not (Test-Path $pythonw)) { throw "pythonw not found: $pythonw" }
if (-not (Test-Path $daemon)) { throw "daemon not found: $daemon" }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$daemon`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "VANTA Farm" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Hidden MuMu Brawl Stars farm (VANTA)" -Force | Out-Null
Write-Output "VANTA Farm registered at logon."
