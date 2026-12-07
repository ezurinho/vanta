# VANTA installer for Windows.
#
# It checks for Python 3.11/3.12, creates a project-local .venv, installs the
# live extra and runs the plain-text preflight. It never installs Python,
# opens the desktop app, starts an emulator or writes to the registry.

[CmdletBinding()]
param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$Log = Join-Path $Root "install.log"
$Official = "https://www.python.org/downloads/windows/"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "== $Text"
}

function Get-PythonVersion([string]$Exe, [string[]]$Prefix) {
    $Arguments = @($Prefix) + @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")
    try {
        $Version = (& $Exe @Arguments 2>$null | Select-Object -Last 1).Trim()
        if ($LASTEXITCODE -eq 0 -and $Version -match '^\d+\.\d+$') {
            return $Version
        }
    } catch {
        return $null
    }
    return $null
}

function Find-SupportedPython {
    $Candidates = @()
    if ($Python) {
        $Candidates += [pscustomobject]@{ Exe = $Python; Prefix = @(); Label = $Python }
    }
    $Py = Get-Command py -ErrorAction SilentlyContinue
    if ($Py) {
        $Candidates += [pscustomobject]@{ Exe = $Py.Source; Prefix = @("-3.12"); Label = "py -3.12" }
        $Candidates += [pscustomobject]@{ Exe = $Py.Source; Prefix = @("-3.11"); Label = "py -3.11" }
    }
    $Command = Get-Command python -ErrorAction SilentlyContinue
    if ($Command) {
        $Candidates += [pscustomobject]@{ Exe = $Command.Source; Prefix = @(); Label = "python" }
    }

    $Seen = @()
    foreach ($Candidate in $Candidates) {
        $Version = Get-PythonVersion $Candidate.Exe $Candidate.Prefix
        if (-not $Version) {
            continue
        }
        $Seen += "$($Candidate.Label) ($Version)"
        if ($Version -eq "3.11" -or $Version -eq "3.12") {
            return [pscustomobject]@{
                Exe = $Candidate.Exe
                Prefix = $Candidate.Prefix
                Version = $Version
                Label = $Candidate.Label
            }
        }
    }
    if ($Seen.Count -gt 0) {
        Write-Host "Encontre Python, pero no una version soportada: $($Seen -join ', ')"
    }
    return $null
}

Write-Step "Python 3.11 o 3.12"
$Found = Find-SupportedPython
if (-not $Found) {
    Write-Host "Falta Python 3.11 o 3.12 de 64 bits."
    Write-Host "Descargalo en: $Official"
    Write-Host "Marca 'Add python.exe to PATH' durante la instalacion y abre una"
    Write-Host "PowerShell nueva. Este script no instala Python por su cuenta."
    exit 2
}
Write-Host "Usando $($Found.Label) ($($Found.Version))."

Write-Step "Entorno del proyecto"
if (Test-Path $VenvPython) {
    $VenvVersion = Get-PythonVersion $VenvPython @()
    if (-not $VenvVersion -or ($VenvVersion -ne "3.11" -and $VenvVersion -ne "3.12")) {
        Write-Host "El .venv existente no usa Python 3.11/3.12 ($VenvVersion)."
        Write-Host "Renombra o borra la carpeta .venv y vuelve a ejecutar este script."
        exit 3
    }
    Write-Host "Reutilizando $Venv (Python $VenvVersion)"
} else {
    if (Test-Path $Venv) {
        Write-Host "La carpeta .venv existe pero no tiene Scripts\python.exe."
        Write-Host "Renombrala o borrala y vuelve a ejecutar este script."
        exit 3
    }
    Write-Host "Creando $Venv"
    $VenvArguments = @($Found.Prefix) + @("-m", "venv", $Venv)
    & $Found.Exe @VenvArguments
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        Write-Host "No se pudo crear el entorno virtual."
        Write-Host "Comprueba que la carpeta del proyecto se puede escribir y que"
        Write-Host "Python 3.11/3.12 esta instalado para el usuario actual."
        exit 3
    }
}

Write-Step "Dependencias live"
Write-Host "Instalando .[live] en el entorno del proyecto."
# PowerShell 5 turns native stderr into a terminating error when
# ErrorActionPreference is Stop. pip writes normal progress to stderr, so
# capture it as text and decide with the process exit code instead.
$PreviousErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $PipOutput = & $VenvPython -m pip install -e ".[live]" 2>&1
    $PipExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $PreviousErrorAction
}
$PipOutput | Set-Content -Path $Log -Encoding UTF8
if ($PipExit -ne 0) {
    Write-Host "La instalacion de dependencias fallo (codigo $PipExit)."
    Write-Host "Ultimas lineas del registro:"
    Get-Content -Path $Log -Tail 12
    Write-Host "Comprueba la conexion y vuelve a ejecutar install.ps1."
    exit 4
}

Write-Step "Comprobacion"
& $VenvPython -m vanta.live --check --lang es
$CheckExit = $LASTEXITCODE
if ($CheckExit -eq 0) {
    Write-Host ""
    Write-Host "Instalacion terminada y preflight LISTO."
    Write-Host "Siguiente paso: .\.venv\Scripts\python.exe -m vanta setup"
    exit 0
}
if ($CheckExit -eq 5) {
    Write-Host ""
    Write-Host "Instalacion terminada, pero el preflight no esta LISTO."
    Write-Host "No es un fallo de este instalador: las lineas FALTA/FALLA dicen"
    Write-Host "que falta. Para detectar el emulador o el telefono:"
    Write-Host "  .\.venv\Scripts\python.exe -m vanta setup"
    exit 0
}

Write-Host ""
Write-Host "El preflight termino con un error inesperado (codigo $CheckExit)."
Write-Host "Ejecuta .\.venv\Scripts\python.exe -m vanta.live --check --lang es"
Write-Host "para ver la linea que falla."
exit $CheckExit
