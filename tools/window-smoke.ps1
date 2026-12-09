param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Arguments = "",
    [string]$WindowTitle = "",
    [string]$Out = "window-smoke.png",
    [int]$TimeoutSeconds = 90,
    [switch]$SelfTest,
    [string]$SelfTestArguments = "--self-test",
    [switch]$ConsoleApp,
    [string]$ConsoleTitle = "",
    [string]$WorkingDirectory = "",
    [string]$HealthUrl = "",
    [int]$SettleSeconds = 0,
    [switch]$KeepRunning
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public class SmokeWin {
    public delegate bool EnumProc(IntPtr hwnd, IntPtr lparam);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr lparam);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);

    public static List<IntPtr> Windows() {
        var list = new List<IntPtr>();
        EnumWindows((hwnd, lparam) => { list.Add(hwnd); return true; }, IntPtr.Zero);
        return list;
    }
}
"@

function Stop-Tree([int]$ProcessId) {
    if ($ProcessId -le 0) { return }
    & taskkill.exe /T /F /PID $ProcessId 2>$null | Out-Null
}

function Get-WindowInfo {
    $items = @()
    foreach ($hwnd in [SmokeWin]::Windows()) {
        if (-not [SmokeWin]::IsWindowVisible($hwnd)) { continue }
        $rect = New-Object SmokeWin+RECT
        if (-not [SmokeWin]::GetWindowRect($hwnd, [ref]$rect)) { continue }
        $width = $rect.Right - $rect.Left
        $height = $rect.Bottom - $rect.Top
        if ($width -lt 120 -or $height -lt 80) { continue }
        $text = New-Object System.Text.StringBuilder 512
        [void][SmokeWin]::GetWindowText($hwnd, $text, $text.Capacity)
        $class = New-Object System.Text.StringBuilder 256
        [void][SmokeWin]::GetClassName($hwnd, $class, $class.Capacity)
        $owner = 0
        [void][SmokeWin]::GetWindowThreadProcessId($hwnd, [ref]$owner)
        $items += [pscustomobject]@{
            Hwnd = $hwnd
            Title = $text.ToString()
            Class = $class.ToString()
            ProcessId = [int]$owner
            Width = $width
            Height = $height
            Left = $rect.Left
            Top = $rect.Top
        }
    }
    return $items
}

function Get-ColourStats([System.Drawing.Bitmap]$Bitmap) {
    $data = $Bitmap.LockBits(
        (New-Object System.Drawing.Rectangle 0, 0, $Bitmap.Width, $Bitmap.Height),
        [System.Drawing.Imaging.ImageLockMode]::ReadOnly,
        [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $bytes = New-Object byte[] ($data.Stride * $data.Height)
    [System.Runtime.InteropServices.Marshal]::Copy($data.Scan0, $bytes, 0, $bytes.Length)
    $Bitmap.UnlockBits($data)
    $colors = New-Object 'System.Collections.Generic.Dictionary[int,int]'
    for ($y = 0; $y -lt $Bitmap.Height; $y += 4) {
        for ($x = 0; $x -lt $Bitmap.Width; $x += 4) {
            $at = $y * $data.Stride + $x * 4
            $rgb = ($bytes[$at] -shl 16) -bor ($bytes[$at + 1] -shl 8) -bor $bytes[$at + 2]
            if ($colors.ContainsKey($rgb)) { $colors[$rgb]++ } else { $colors[$rgb] = 1 }
        }
    }
    $samples = 0
    foreach ($count in $colors.Values) { $samples += $count }
    $top = ($colors.Values | Measure-Object -Maximum).Maximum
    return [pscustomobject]@{
        Colours = $colors.Count
        Share = if ($samples -gt 0) { $top / $samples } else { 1.0 }
    }
}

function Save-Capture([System.Drawing.Bitmap]$Bitmap, [string]$Path) {
    $Bitmap.Save((Join-Path $PWD $Path), [System.Drawing.Imaging.ImageFormat]::Png)
}

if ($SelfTest) {
    Write-Output "self-test: $Exe $SelfTestArguments"
    $test = Start-Process -FilePath $Exe -ArgumentList $SelfTestArguments -Wait -PassThru -NoNewWindow
    if ($test.ExitCode -ne 0) { throw "self-test failed with exit code $($test.ExitCode)" }
    Write-Output "self-test: pass"
}

$stdout = Join-Path $PWD "window-smoke.out.txt"
$stderr = Join-Path $PWD "window-smoke.err.txt"
if ($ConsoleApp) {
    if (-not $ConsoleTitle) { $ConsoleTitle = "window smoke" }
    $line = "title $ConsoleTitle & `"$Exe`" $Arguments & echo. & echo Exit %ERRORLEVEL% & pause"
    $start = @{
        FilePath = "cmd.exe"
        ArgumentList = @("/c", $line)
        PassThru = $true
        WindowStyle = "Normal"
    }
    if ($WorkingDirectory) { $start.WorkingDirectory = $WorkingDirectory }
    $started = Start-Process @start
    if ($WindowTitle -eq "") { $WindowTitle = $ConsoleTitle }
    Write-Output "started console: pid $($started.Id), title '$ConsoleTitle'"
} else {
    $started = Start-Process -FilePath $Exe -ArgumentList $Arguments -PassThru `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    Write-Output "started: pid $($started.Id)"
}

try {
    $window = $null
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $all = Get-WindowInfo
        if ($WindowTitle) {
            $window = $all | Where-Object { $_.Title -match $WindowTitle } | Select-Object -First 1
        } else {
            $window = $all | Where-Object { $_.ProcessId -eq $started.Id } | Select-Object -First 1
        }
        if ($window) { break }
        if ($started.HasExited) {
            $out = if (Test-Path $stdout) { (Get-Content $stdout -Raw) } else { "" }
            $err = if (Test-Path $stderr) { (Get-Content $stderr -Raw) } else { "" }
            throw "the process exited with code $($started.ExitCode) before it showed a window`n$out`n$err"
        }
        Start-Sleep -Milliseconds 500
    }
    if (-not $window) {
        throw "no window matched within $TimeoutSeconds seconds (title pattern: '$WindowTitle', pid $($started.Id))"
    }
    Write-Output "window: '$($window.Title)' class '$($window.Class)' $($window.Width)x$($window.Height)"

    if ($HealthUrl) {
        $healthy = $false
        for ($attempt = 0; $attempt -lt 60; $attempt++) {
            try {
                $response = Invoke-WebRequest -UseBasicParsing -Uri $HealthUrl -TimeoutSec 2
                if ($response.StatusCode -eq 200) { $healthy = $true; break }
            } catch { }
            Start-Sleep -Milliseconds 500
        }
        if (-not $healthy) { throw "the server did not answer $HealthUrl" }
        Write-Output "health: $HealthUrl answered 200"
    }
    if ($SettleSeconds -gt 0) { Start-Sleep -Seconds $SettleSeconds }

    $bitmap = New-Object System.Drawing.Bitmap($window.Width, $window.Height)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $hdc = $graphics.GetHdc()
    $printed = [SmokeWin]::PrintWindow($window.Hwnd, $hdc, 2)
    $graphics.ReleaseHdc($hdc)
    $graphics.Dispose()
    $stats = Get-ColourStats $bitmap
    $capture = "print_window"
    if (-not $printed -or $stats.Colours -lt 8 -or $stats.Share -gt 0.995) {
        Write-Output "PrintWindow produced $($stats.Colours) colours; trying the screen"
        $bitmap.Dispose()
        $bitmap = New-Object System.Drawing.Bitmap($window.Width, $window.Height)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.CopyFromScreen($window.Left, $window.Top, 0, 0, $bitmap.Size)
        $graphics.Dispose()
        $stats = Get-ColourStats $bitmap
        $capture = "copy_from_screen"
    }
    Save-Capture $bitmap $Out
    $bitmap.Dispose()

    $report = [pscustomobject]@{
        title = $window.Title
        class = $window.Class
        width = $window.Width
        height = $window.Height
        kind = if ($ConsoleApp) { "console" } else { "window" }
        capture = $capture
        unique_colours = $stats.Colours
        top_colour_share = [math]::Round($stats.Share, 4)
        screenshot = $Out
    }
    $reportPath = [System.IO.Path]::ChangeExtension((Join-Path $PWD $Out), ".json")
    $report | ConvertTo-Json | Set-Content -Encoding utf8 $reportPath
    Write-Output ($report | ConvertTo-Json -Compress)

    if ($stats.Colours -lt 8) { throw "screenshot has only $($stats.Colours) colours; the window did not draw" }
    if ($stats.Share -gt 0.995) { throw "one colour covers $([math]::Round($stats.Share * 100, 2))% of the screenshot" }
    Write-Output "window smoke: pass"
} finally {
    if (-not $KeepRunning) {
        # In console mode the window belongs to the terminal host, not to the
        # app. Killing that host can kill the runner's own shell. Stop the
        # cmd.exe tree instead; its child console closes with it.
        if ($window -and $window.ProcessId -and -not $ConsoleApp) { Stop-Tree $window.ProcessId }
        Stop-Tree $started.Id
    }
}
