# VANTA installer for Windows.
#
# Double-click install.cmd (or run this file with -ExecutionPolicy Bypass). It
# is a per-user install: it never writes to the registry, never changes PATH,
# never asks for administrator rights and never starts MuMu, BlueStacks,
# LDPlayer, Brawl Stars or a browser. The only network use is downloading the
# pinned python.org/pip assets while installing; -DryRun and -Check are offline.
#
# The Python logic is in installer.py. This script owns the bootstrap that has
# to work before Python exists: detect an interpreter, or download the official
# embeddable ZIP, verify its SHA-256, add the matching Tk runtime and seed pip.

[CmdletBinding()]
param(
    [switch]$DryRun,
    [switch]$Check,
    [string]$Python = "",
    [string]$InstallRoot = ""
)

$ErrorActionPreference = "Stop"
try {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $env:PYTHONIOENCODING = "utf-8"
} catch { }
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$ManifestPath = Join-Path $Root "installer-manifest.json"
# Even the interpreter probes are read-only: no __pycache__ from python -c.
$env:PYTHONDONTWRITEBYTECODE = "1"
$OfficialPython = "https://www.python.org/downloads/windows/"

if ($DryRun -and $Check) {
    Write-Host "Usa -DryRun o -Check, no los dos a la vez."
    exit 2
}

if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = $Root
}
if (-not [IO.Path]::IsPathRooted($InstallRoot)) {
    $InstallRoot = Join-Path (Get-Location) $InstallRoot
}
$InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
$VantaHome = Join-Path $InstallRoot ".vanta"
$Downloads = Join-Path $VantaHome "downloads"
$Launcher = Join-Path $InstallRoot "vanta.cmd"
$Log = Join-Path $InstallRoot "install.log"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "== $Text"
}

function Get-Manifest {
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
        throw "Falta $ManifestPath. Descarga el repositorio completo."
    }
    return (Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Get-Architecture {
    $Machine = $env:PROCESSOR_ARCHITEW6432
    if ([string]::IsNullOrWhiteSpace($Machine)) {
        $Machine = $env:PROCESSOR_ARCHITECTURE
    }
    switch (($Machine + "").ToUpperInvariant()) {
        "AMD64" { return "amd64" }
        "X86_64" { return "amd64" }
        "ARM64" { return "arm64" }
        "AARCH64" { return "arm64" }
        default {
            throw "Arquitectura no soportada ($Machine). VANTA necesita Windows x64 o ARM64; descarga el paquete oficial de $OfficialPython"
        }
    }
}

function Get-PythonVersion([string]$Exe, [string[]]$Prefix) {
    $Code = "import sys; print('%d.%d %s' % (sys.version_info[0], sys.version_info[1], '64' if sys.maxsize > 2**32 else '32'))"
    $Arguments = @($Prefix) + @("-c", $Code)
    # Redirected, windowless process with a bounded wait: a broken python or
    # Store alias must not leave the double-click console hanging.
    $Quoted = @($Arguments | ForEach-Object {
        if ($_ -match '\s') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ }
    }) -join ' '
    $Process = $null
    try {
        $Info = New-Object System.Diagnostics.ProcessStartInfo
        $Info.FileName = $Exe
        $Info.Arguments = $Quoted
        $Info.UseShellExecute = $false
        $Info.CreateNoWindow = $true
        $Info.RedirectStandardOutput = $true
        $Info.RedirectStandardError = $true
        $Process = New-Object System.Diagnostics.Process
        $Process.StartInfo = $Info
        if (-not $Process.Start()) { return $null }
        if (-not $Process.WaitForExit(5000)) {
            try { $Process.Kill() } catch { }
            return $null
        }
        $Version = $Process.StandardOutput.ReadToEnd().Trim()
        if ($Process.ExitCode -eq 0 -and $Version -match '^(\d+\.\d+) 64$') {
            return $Matches[1]
        }
    } catch {
        return $null
    } finally {
        if ($Process) { $Process.Dispose() }
    }
    return $null
}

function Find-SupportedPython {
    $Candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Python)) {
        $Candidates += [pscustomobject]@{ Exe = $Python; Prefix = @(); Label = $Python }
    } else {
        $Py = Get-Command py -ErrorAction SilentlyContinue
        if ($Py) {
            $Candidates += [pscustomobject]@{ Exe = $Py.Source; Prefix = @("-3.12"); Label = "py -3.12" }
            $Candidates += [pscustomobject]@{ Exe = $Py.Source; Prefix = @("-3.11"); Label = "py -3.11" }
        }
        foreach ($Name in @("python3.12", "python3.11", "python")) {
            $Command = Get-Command $Name -ErrorAction SilentlyContinue
            if ($Command -and $Command.Source -notmatch '(?i)\\WindowsApps\\') {
                $Candidates += [pscustomobject]@{ Exe = $Command.Source; Prefix = @(); Label = $Name }
            }
        }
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
        Write-Host "Hay Python, pero ninguno soportado: $($Seen -join ', ')."
    }
    return $null
}

function Start-InstallerLog {
    try {
        New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
        Start-Transcript -Path $Log -Force | Out-Null
        return $true
    } catch {
        Write-Host "No se pudo escribir $Log; la instalación puede continuar."
        return $false
    }
}

function Stop-InstallerLog([bool]$Started) {
    if ($Started) {
        try { Stop-Transcript | Out-Null } catch { }
    }
}

function Find-Adb {
    $Pf86 = ${env:ProgramFiles(x86)}
    if ([string]::IsNullOrWhiteSpace($Pf86)) { $Pf86 = "C:\Program Files (x86)" }
    $Configured = $env:VANTA_ADB
    if ($Configured -and (Test-Path -LiteralPath $Configured -PathType Leaf)) {
        return $Configured
    }
    $Command = Get-Command adb -ErrorAction SilentlyContinue
    if ($Command) {
        return $Command.Source
    }
    $Candidates = @(
        (Join-Path $env:ProgramFiles "Netease\MuMuPlayer\nx_main\adb.exe"),
        (Join-Path $env:ProgramFiles "Netease\MuMuPlayer-12.0\shell\adb.exe"),
        (Join-Path $env:ProgramFiles "Netease\MuMuPlayer-12.0\nx_main\adb.exe"),
        (Join-Path $env:ProgramFiles "BlueStacks_nxt\HD-Adb.exe"),
        (Join-Path $env:ProgramFiles "BlueStacks\HD-Adb.exe"),
        (Join-Path $env:ProgramFiles "BlueStacks_msi5\HD-Adb.exe"),
        (Join-Path ${env:SystemDrive} "LDPlayer\LDPlayer9\adb.exe"),
        (Join-Path ${env:SystemDrive} "LDPlayer\LDPlayer4.0\adb.exe"),
        (Join-Path $env:ProgramFiles "LDPlayer\LDPlayer9\adb.exe"),
        (Join-Path $Pf86 "Netease\MuMuPlayer\nx_main\adb.exe")
    )
    if ($env:ANDROID_HOME) {
        $Candidates += (Join-Path $env:ANDROID_HOME "platform-tools\adb.exe")
    }
    if ($env:ANDROID_SDK_ROOT) {
        $Candidates += (Join-Path $env:ANDROID_SDK_ROOT "platform-tools\adb.exe")
    }
    if ($env:LOCALAPPDATA) {
        $Candidates += (Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe")
    }
    foreach ($Candidate in $Candidates) {
        if ($Candidate -and (Test-Path -LiteralPath $Candidate -PathType Leaf)) {
            return $Candidate
        }
    }
    return $null
}

function Find-Emulators {
    $Found = @()
    $Checks = @(
        @("MuMu", (Join-Path $env:ProgramFiles "Netease\MuMuPlayer")),
        @("MuMu", (Join-Path $env:ProgramFiles "Netease\MuMuPlayer-12.0")),
        @("BlueStacks", (Join-Path $env:ProgramFiles "BlueStacks_nxt")),
        @("BlueStacks", (Join-Path $env:ProgramFiles "BlueStacks")),
        @("BlueStacks", (Join-Path $env:ProgramFiles "BlueStacks_msi5")),
        @("LDPlayer", (Join-Path ${env:SystemDrive} "LDPlayer\LDPlayer9")),
        @("LDPlayer", (Join-Path $env:ProgramFiles "LDPlayer\LDPlayer9"))
    )
    foreach ($Item in $Checks) {
        if (Test-Path -LiteralPath $Item[1]) {
            $Found += $Item[0]
        }
    }
    return ($Found | Select-Object -Unique)
}

function Write-LocalEnvironment([object]$Manifest, [bool]$InstalledPython) {
    $Adb = Find-Adb
    $Emulators = @(Find-Emulators)
    $Scrcpy = $env:VANTA_SCRCPY
    if (-not $Scrcpy -or -not (Test-Path -LiteralPath $Scrcpy -PathType Leaf)) {
        $ScrcpyCommand = Get-Command scrcpy -ErrorAction SilentlyContinue
        if ($ScrcpyCommand) { $Scrcpy = $ScrcpyCommand.Source }
    }
    $ModelEnv = $env:VANTA_MODEL
    if (-not [string]::IsNullOrWhiteSpace($ModelEnv)) {
        $ModelPresent = Test-Path -LiteralPath $ModelEnv -PathType Leaf
        $ModelDetail = if ($ModelPresent) { $ModelEnv } else { "VANTA_MODEL no existe: $ModelEnv" }
    } else {
        $ModelPresent = @(Get-ChildItem -Path (Join-Path $InstallRoot "models") -Filter *.onnx -ErrorAction SilentlyContinue).Count -gt 0
        $ModelDetail = if ($ModelPresent) { "hay un .onnx en models" } else { "ninguno en models (barras + escena)" }
    }
    $OnnxPresent = Test-Path -LiteralPath (Join-Path $PythonDir "Lib\site-packages\onnxruntime")

    if ($InstalledPython) {
        Write-Host ("OK    {0,-13} {1}" -f "python", $Embedded)
    } else {
        Write-Host ("FALTA {0,-13} no hay Python 3.11/3.12; install.cmd puede instalar el runtime privado" -f "python")
    }
    if ($Emulators.Count -gt 0) {
        Write-Host ("OK    {0,-13} {1}" -f "emuladores", ($Emulators -join ", "))
    } else {
        Write-Host ("AVISO {0,-13} MuMu, BlueStacks y LDPlayer no encontrados" -f "emuladores")
        Write-Host "     -> instala uno y ábrelo; VANTA no inicia emuladores."
    }
    if ($Adb) {
        Write-Host ("OK    {0,-13} {1}" -f "adb", $Adb)
        Write-Host ("SIN VERIF. {0,-13} no comprobado: este modo no ejecuta adb; usa vanta.cmd setup" -f "dispositivo")
        Write-Host ("SIN VERIF. {0,-13} no comprobado: usa vanta.cmd setup o vanta.cmd --check" -f "teléfono")
    } else {
        Write-Host ("FALTA {0,-13} no encontrado" -f "adb")
        Write-Host ("     -> instala Android platform-tools con: {0}" -f $Manifest.links.adb_command)
        Write-Host ("     -> o descarga: {0}" -f $Manifest.links.adb_download)
        Write-Host ("FALTA {0,-13} no detectado sin adb" -f "teléfono")
    }
    if ($Scrcpy) {
        Write-Host ("OK    {0,-13} {1}" -f "scrcpy", $Scrcpy)
    } else {
        Write-Host ("AVISO {0,-13} no instalado (la captura por ventana no lo necesita)" -f "scrcpy")
        Write-Host ("     -> {0}" -f $Manifest.links.scrcpy_command)
        Write-Host ("     -> {0}" -f $Manifest.links.scrcpy_download)
    }
    if ($OnnxPresent) {
        Write-Host ("OK    {0,-13} instalado en el runtime privado" -f "onnxruntime")
    } else {
        Write-Host ("FALTA {0,-13} no instalado: no se pueden leer los pesos" -f "onnxruntime")
        Write-Host ("     -> python -m pip install onnxruntime · {0}" -f $Manifest.links.onnxruntime_download)
    }
    if ($ModelPresent) {
        Write-Host ("OK    {0,-13} {1}" -f "modelo", $ModelDetail)
    } else {
        Write-Host ("AVISO {0,-13} {1}" -f "modelo", $ModelDetail)
        Write-Host "     -> pon un .onnx en models o define VANTA_MODEL; ver docs/LIVESETUP.md."
    }
}

function Show-LocalPlan([object]$Manifest, [string]$Arch, [bool]$InstalledPython) {
    $Build = $Manifest.python.builds.$Arch
    $Dependencies = ($Manifest.dependencies -join " ")
    Write-Host "VANTA installer · DryRun"
    Write-Host "No se descarga ni se escribe nada. Estas son las acciones preparadas:"
    Write-Host ""
    Write-Host "Arquitectura detectada: $Arch"
    Write-Host "Carpeta de la app: $InstallRoot"
    Write-Host "Runtime privado: $PythonDir"
    Write-Host "Launcher: $Launcher"
    Write-Host ""
    $Number = 0
    $Number++; Write-Host ("{0,2}. Descargar el Python embeddable oficial: {1}" -f $Number, $Build.embeddable.url)
    $Number++; Write-Host ("{0,2}. Verificar SHA-256 {1} antes de extraer." -f $Number, $Build.embeddable.sha256)
    $Number++; Write-Host ("{0,2}. Extraerlo en {1}." -f $Number, $PythonDir)
    $Number++; Write-Host ("{0,2}. Descargar el ZIP completo oficial para copiar Tk: {1}" -f $Number, $Build.full.url)
    $Number++; Write-Host ("{0,2}. Verificar SHA-256 {1} y copiar _tkinter, tcl86t, tk86t, zlib1, Lib\tkinter y tcl." -f $Number, $Build.full.sha256)
    $Number++; Write-Host ("{0,2}. Habilitar DLLs, Lib, Lib\site-packages e import site." -f $Number)
    $Number++; Write-Host ("{0,2}. Descargar pip {1}, verificar SHA-256 {2} y extraerlo." -f $Number, $Manifest.pip.version, $Manifest.pip.sha256)
    $Number++; Write-Host ("{0,2}. Ejecutar: `"{1}`" -m pip install {2}." -f $Number, $Embedded, $Dependencies)
    $Number++; Write-Host ("{0,2}. Escribir {1} y vanta_boot.py con el python privado y un acceso que abra la app." -f $Number, $Launcher)
    if ($InstallRoot.TrimEnd('\') -ne $Root.TrimEnd('\')) {
        $Number++; Write-Host ("{0,2}. Copiar vanta, assets, playstyles, models y pyproject.toml a {1}." -f $Number, $InstallRoot)
    }
    $Number++; Write-Host ("{0,2}. Escribir el log en {1} y el estado .vanta/install.json." -f $Number, $Log)
    Write-Host ""
    Write-Host "Comprobación de entorno (solo lectura):"
    Write-LocalEnvironment $Manifest $InstalledPython
}

function Show-LocalCheck([object]$Manifest, [bool]$InstalledPython) {
    Write-Host "VANTA installer · Check"
    Write-Host "Solo lectura: no descarga, no crea carpetas y no modifica el sistema."
    Write-Host "Carpeta de la app: $InstallRoot"
    Write-Host ""
    Write-LocalEnvironment $Manifest $InstalledPython
}

function Copy-AppFiles([string]$Source, [string]$Target) {
    $SourceFull = [IO.Path]::GetFullPath($Source).TrimEnd('\')
    $TargetFull = [IO.Path]::GetFullPath($Target).TrimEnd('\')
    if ($SourceFull -eq $TargetFull) { return }
    New-Item -ItemType Directory -Force -Path $TargetFull | Out-Null
    Write-Host "Copiando la app desde $SourceFull a $TargetFull ..."
    foreach ($Name in @("vanta", "assets", "playstyles", "config")) {
        $From = Join-Path $SourceFull $Name
        if (Test-Path -LiteralPath $From) {
            $To = Join-Path $TargetFull $Name
            if (Test-Path -LiteralPath $To) { Remove-Item -LiteralPath $To -Recurse -Force }
            Copy-Item -LiteralPath $From -Destination $To -Recurse -Force
        }
    }
    foreach ($Name in @("models")) {
        $From = Join-Path $SourceFull $Name
        if (Test-Path -LiteralPath $From) {
            $To = Join-Path $TargetFull $Name
            New-Item -ItemType Directory -Force -Path $To | Out-Null
            Copy-Item -Path (Join-Path $From "*") -Destination $To -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    foreach ($Name in @("pyproject.toml", "README.md", "LICENSE")) {
        $From = Join-Path $SourceFull $Name
        if (Test-Path -LiteralPath $From -PathType Leaf) {
            Copy-Item -LiteralPath $From -Destination (Join-Path $TargetFull $Name) -Force
        }
    }
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-VerifiedArchive([object]$Archive, [string]$FileName) {
    New-Item -ItemType Directory -Force -Path $Downloads | Out-Null
    $Destination = Join-Path $Downloads $FileName
    if (Test-Path -LiteralPath $Destination -PathType Leaf) {
        if ((Get-Sha256 $Destination) -eq $Archive.sha256.ToLowerInvariant()) {
            return $Destination
        }
        throw "El archivo en caché $Destination no coincide con el hash esperado. Bórralo y reintenta."
    }
    $Partial = $Destination + ".part"
    if (Test-Path -LiteralPath $Partial) {
        Remove-Item -LiteralPath $Partial -Force
    }
    Write-Host "Descargando $($Archive.url) ..."
    try {
        Invoke-WebRequest -Uri $Archive.url -OutFile $Partial -UseBasicParsing
    } catch {
        if (Test-Path -LiteralPath $Partial) { Remove-Item -LiteralPath $Partial -Force }
        throw "No se pudo descargar $($Archive.url): $($_.Exception.Message)"
    }
    $Actual = Get-Sha256 $Partial
    if ($Actual -ne $Archive.sha256.ToLowerInvariant()) {
        Remove-Item -LiteralPath $Partial -Force
        throw "Hash incorrecto para $($Archive.url). Esperado $($Archive.sha256), recibido $Actual. No se extrajo nada."
    }
    Move-Item -LiteralPath $Partial -Destination $Destination -Force
    return $Destination
}

function Expand-ZipEntry([System.IO.Compression.ZipArchiveEntry]$Entry, [string]$Destination) {
    if ($Entry.FullName.EndsWith("/")) {
        return
    }
    $Target = Join-Path $Destination ($Entry.FullName.Replace("/", [IO.Path]::DirectorySeparatorChar))
    $Parent = Split-Path -Parent $Target
    if ($Parent) {
        New-Item -ItemType Directory -Force -Path $Parent | Out-Null
    }
    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($Entry, $Target, $true)
}

function Expand-ZipInto([string]$ZipPath, [string]$Destination, [string[]]$OnlyPrefixes) {
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $Archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        foreach ($Entry in $Archive.Entries) {
            $Name = $Entry.FullName.Replace("\", "/")
            $Selected = $false
            if ($null -eq $OnlyPrefixes) {
                $Selected = $true
            } else {
                foreach ($Prefix in $OnlyPrefixes) {
                    if ($Name -eq $Prefix -or $Name.StartsWith($Prefix)) {
                        $Selected = $true
                        break
                    }
                }
            }
            if ($Selected) {
                Expand-ZipEntry $Entry $Destination
            }
        }
    } finally {
        $Archive.Dispose()
    }
}

function Enable-SitePackages([string]$Directory) {
    $Pth = Get-ChildItem -LiteralPath $Directory -Filter "python*._pth" -File |
        Select-Object -First 1
    if (-not $Pth) {
        throw "No encontré python312._pth en $Directory; el ZIP no tiene el formato esperado."
    }
    $Lines = @(Get-Content -LiteralPath $Pth.FullName -Encoding ASCII)
    foreach ($Entry in @("DLLs", "Lib", "Lib\site-packages")) {
        if ($Lines -notcontains $Entry) {
            $Lines += $Entry
        }
    }
    $HasSite = $false
    $Lines = $Lines | ForEach-Object {
        if ($_ -match '^\s*#\s*import site\s*$') {
            $HasSite = $true
            "import site"
        } elseif ($_ -match '^\s*import site\s*$') {
            $HasSite = $true
            $_
        } else {
            $_
        }
    }
    if (-not $HasSite) {
        $Lines += "import site"
    }
    Set-Content -LiteralPath $Pth.FullName -Value $Lines -Encoding ASCII
}

function Install-PrivatePython([object]$Manifest, [string]$Arch) {
    $Build = $Manifest.python.builds.$Arch
    $EmbedZip = Get-VerifiedArchive $Build.embeddable ("python-{0}-embed-{1}.zip" -f $Manifest.python.version, $Arch)
    $FullZip = Get-VerifiedArchive $Build.full ("python-{0}-full-{1}.zip" -f $Manifest.python.version, $Arch)
    $PipZip = Get-VerifiedArchive $Manifest.pip ("pip-{0}.whl" -f $Manifest.pip.version)

    Write-Step "Runtime privado $($Manifest.python.version) ($Arch)"
    if (Test-Path -LiteralPath $PythonDir) {
        if (-not (Test-Path -LiteralPath $Embedded)) {
            Remove-Item -LiteralPath $PythonDir -Recurse -Force
        }
    }
    New-Item -ItemType Directory -Force -Path $PythonDir | Out-Null
    Expand-Archive -LiteralPath $EmbedZip -DestinationPath $PythonDir -Force
    Write-Host "Python embeddable extraído en $PythonDir."

    Write-Step "Tk oficial (para la app de escritorio)"
    Expand-ZipInto $FullZip $PythonDir @($Manifest.tk_entries)
    Write-Host "Tk copiado desde el ZIP completo oficial."

    Write-Step "pip privado"
    Enable-SitePackages $PythonDir
    $Site = Join-Path $PythonDir "Lib\site-packages"
    Expand-ZipInto $PipZip $Site $null
    $env:PYTHONNOUSERSITE = "1"
    $env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
    & $Embedded -m pip --version
    if ($LASTEXITCODE -ne 0) {
        throw "El pip privado no arranca. Revisa $Log y vuelve a ejecutar install.cmd."
    }
}

$Manifest = Get-Manifest
$Arch = Get-Architecture
$PythonDir = Join-Path $VantaHome ("python-{0}-{1}" -f $Manifest.python.version, $Arch)
$Embedded = Join-Path $PythonDir "python.exe"
$HasPrivatePython = Test-Path -LiteralPath $Embedded -PathType Leaf
$Found = Find-SupportedPython

if ($Found) {
    Write-Host "Usando $($Found.Label) ($($Found.Version)); no hace falta descargar Python."
    $Mode = if ($DryRun) { "dry-run" } elseif ($Check) { "check" } else { "install" }
    if ($Mode -eq "install") {
        try {
            Copy-AppFiles $Root $InstallRoot
        } catch {
            Write-Host "ERROR: no se pudo copiar la app a ${InstallRoot}: $($_.Exception.Message)"
            exit 4
        }
    }
    $Started = $false
    if ($Mode -eq "install") { $Started = Start-InstallerLog }
    $env:PYTHONDONTWRITEBYTECODE = "1"
    $Args = @((Join-Path $Root "installer.py"), $Mode, "--root", $InstallRoot,
        "--python", [string]$Found.Exe, "--python-label", [string]$Found.Label)
    foreach ($PrefixArg in @($Found.Prefix)) {
        if (-not [string]::IsNullOrWhiteSpace([string]$PrefixArg)) {
            $Args += @("--python-arg", [string]$PrefixArg)
        }
    }
    try {
        & $Found.Exe @($Found.Prefix) @Args
        $ExitCode = $LASTEXITCODE
    } finally {
        Stop-InstallerLog $Started
    }
    exit $ExitCode
}

if ($DryRun) {
    Show-LocalPlan $Manifest $Arch $HasPrivatePython
    exit 0
}
if ($Check) {
    Show-LocalCheck $Manifest $HasPrivatePython
    exit 0
}

$Started = Start-InstallerLog
try {
    Write-Host "VANTA installer"
    Write-Host "No se pide administrador: todo queda en $InstallRoot y en el perfil actual."
    Install-PrivatePython $Manifest $Arch
    Copy-AppFiles $Root $InstallRoot
    Write-Host "Instalando VANTA en el runtime privado..."
    & $Embedded (Join-Path $Root "installer.py") install --root $InstallRoot --embedded-python $Embedded
    $ExitCode = $LASTEXITCODE
    if ($ExitCode -ne 0) {
        Write-Host "La instalación de VANTA falló (código $ExitCode). Revisa $Log."
        exit $ExitCode
    }
    Write-Host ""
    Write-Host "Instalación terminada. Abre VANTA con doble clic en $Launcher."
    Write-Host "Para el emulador o el teléfono: $Launcher setup"
    exit 0
} catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)"
    Write-Host "No se modificó nada fuera de $InstallRoot."
    exit 4
} finally {
    Stop-InstallerLog $Started
}
