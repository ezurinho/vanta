<#
VANTA per-user installer.

Usage (no administrator rights):
  powershell -NoProfile -ExecutionPolicy Bypass -File .\install-vanta.ps1 -Zip .\VANTA-0.6.0-win64.zip

It extracts the app under %LOCALAPPDATA%\Vanta\app, keeps profiles,
logs, history and playstyles in %LOCALAPPDATA%\Vanta, and creates a
Desktop and Start Menu shortcut. A new zip replaces only the app folder.
No console stays open: the script writes install.log and returns.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Zip,
    [string]$Name = "VANTA"
)

$ErrorActionPreference = "Stop"
$root = Join-Path $env:LOCALAPPDATA "Vanta"
$app = Join-Path $root "app"
$log = Join-Path $root "install.log"
$temp = Join-Path ([System.IO.Path]::GetTempPath()) ("vanta-install-" + [guid]::NewGuid().ToString("N"))
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VANTA"

function Write-Log([string]$message) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
}

function New-Shortcut([string]$path, [string]$target) {
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($path)
    $shortcut.TargetPath = $target
    $shortcut.WorkingDirectory = Split-Path -Parent $target
    $shortcut.IconLocation = "$target,0"
    $shortcut.Description = "VANTA - Brawl Stars farm"
    $shortcut.Save()
}

try {
    if (-not (Test-Path -LiteralPath $Zip)) {
        throw "Zip not found: $Zip"
    }
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    Write-Log "installing $Zip"
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    Expand-Archive -LiteralPath $Zip -DestinationPath $temp -Force

    $exe = Get-ChildItem -LiteralPath $temp -Filter "VANTA.exe" -File -Recurse |
        Select-Object -First 1
    if ($null -eq $exe) {
        throw "VANTA.exe is missing from the zip"
    }
    $source = $exe.Directory.FullName

    if (Test-Path -LiteralPath $app) {
        Remove-Item -LiteralPath $app -Recurse -Force
    }
    Copy-Item -LiteralPath $source -Destination $app -Recurse -Force
    $target = Join-Path $app "VANTA.exe"

    $desktop = [Environment]::GetFolderPath("Desktop")
    $startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    New-Shortcut (Join-Path $desktop "$Name.lnk") $target
    New-Shortcut (Join-Path $startMenu "$Name.lnk") $target

    New-Item -Path $runKey -Force | Out-Null
    Set-ItemProperty -Path $runKey -Name "DisplayName" -Value $Name
    Set-ItemProperty -Path $runKey -Name "DisplayIcon" -Value $target
    Set-ItemProperty -Path $runKey -Name "InstallLocation" -Value $app
    Set-ItemProperty -Path $runKey -Name "NoModify" -Value 1 -Type DWord
    Set-ItemProperty -Path $runKey -Name "NoRepair" -Value 1 -Type DWord
    Write-Log "installed $target"
    Write-Output "VANTA installed at $app"
}
catch {
    Write-Log "error: $($_.Exception.Message)"
    Write-Error $_
    exit 1
}
finally {
    if (Test-Path -LiteralPath $temp) {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}
