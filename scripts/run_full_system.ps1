#Requires -Version 5.1
<#
.SYNOPSIS
  Start the full SMART_REHAB_IoT stack in titled PowerShell windows (T1-T13).
#>
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

$RuntimeStatePath = Join-Path $ProjectRoot "data\.smart_rehab_launcher.json"
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$TelegramConfig = Join-Path $ProjectRoot "configs\telegram.json"

function Write-Err([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
}

function Test-CommandExists([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Start-NamedTerminal {
    param(
        [Parameter(Mandatory = $true)][string]$Title,
        [Parameter(Mandatory = $true)][string]$CommandBody
    )

    # Write per-window scripts under %TEMP% (avoids OneDrive + makes -File safer).
    # Start-Process ArgumentList must quote -File paths that contain spaces, otherwise
    # PowerShell gets a truncated path, fails instantly, and the window flashes away.
    $rootLiteral = $ProjectRoot.Replace("'", "''")
    $titleLiteral = $Title.Replace("'", "''")
    $scriptDir = Join-Path $env:TEMP "SMART_REHAB_IoT_launcher"
    New-Item -ItemType Directory -Force -Path $scriptDir | Out-Null
    $safeName = ($Title -replace '[^\w\-]+', '_').Trim('_')
    $scriptPath = Join-Path $scriptDir "$safeName.ps1"

    $scriptContent = @"
`$Host.UI.RawUI.WindowTitle = '$titleLiteral'
Set-Location -LiteralPath '$rootLiteral'
Write-Host '[$titleLiteral]' -ForegroundColor Cyan
try {
$CommandBody
} catch {
    Write-Host `$_.Exception.Message -ForegroundColor Red
    Write-Host ''
    Write-Host 'Press Enter to close this window...'
    [void](Read-Host)
}
"@
    Set-Content -LiteralPath $scriptPath -Value $scriptContent -Encoding UTF8

    # Single argument string with quoted -File path (array form drops quotes around spaced paths).
    $argList = "-NoExit -NoProfile -ExecutionPolicy Bypass -File `"$scriptPath`""
    $proc = Start-Process -FilePath "powershell.exe" `
        -WorkingDirectory $ProjectRoot `
        -PassThru `
        -ArgumentList $argList

    return [pscustomobject]@{
        Title = $Title
        Pid   = $proc.Id
    }
}

# ---- Preflight checks ----
$missing = @()
if (-not (Test-Path -LiteralPath $PythonExe)) {
    $missing += ".venv\Scripts\python.exe not found. Create/activate the project venv first."
}
foreach ($tool in @("mosquitto", "mosquitto_pub", "mosquitto_sub")) {
    if (-not (Test-CommandExists $tool)) {
        $missing += "'$tool' not found on PATH."
    }
}
if (-not (Test-Path -LiteralPath $TelegramConfig)) {
    $missing += "configs\telegram.json not found. Copy from configs\telegram.json.example and fill in your values (do not commit secrets)."
}

if ($missing.Count -gt 0) {
    Write-Host "========================================" -ForegroundColor Red
    Write-Host " SMART REHAB IoT - STARTUP ABORTED" -ForegroundColor Red
    Write-Host "========================================" -ForegroundColor Red
    foreach ($item in $missing) {
        Write-Err $item
    }
    exit 1
}

New-Item -ItemType Directory -Force -Path (Join-Path $ProjectRoot "data") | Out-Null

Write-Host "Project root: $ProjectRoot"
Write-Host "Launching SMART REHAB IoT services..."
Write-Host ""

$launched = @()

# T1 Mosquitto
$launched += Start-NamedTerminal -Title "T1 - Mosquitto" -CommandBody "mosquitto -v"
Start-Sleep -Seconds 2

# T2 System Catalog
$launched += Start-NamedTerminal -Title "T2 - System Catalog" -CommandBody ".\.venv\Scripts\python.exe -m catalog.system_catalog --config configs/catalog.json"
Start-Sleep -Seconds 2

# T3-T9 controllers / dashboard
$launched += Start-NamedTerminal -Title "T3 - ThingSpeak Local Adapter" -CommandBody ".\.venv\Scripts\python.exe -m adapter.thingspeak_adapter --config configs/thingspeak.json"
$launched += Start-NamedTerminal -Title "T4 - Vital Signs" -CommandBody ".\.venv\Scripts\python.exe -m control.vital_signs_controller --config configs/controllers.json"
$launched += Start-NamedTerminal -Title "T5 - Activity" -CommandBody ".\.venv\Scripts\python.exe -m control.activity_controller --config configs/controllers.json"
$launched += Start-NamedTerminal -Title "T6 - Sleep" -CommandBody ".\.venv\Scripts\python.exe -m control.sleep_controller --config configs/controllers.json"
$launched += Start-NamedTerminal -Title "T7 - Medication" -CommandBody ".\.venv\Scripts\python.exe -m control.medication_controller --config configs/controllers.json"
$launched += Start-NamedTerminal -Title "T8 - Reminder Scheduler" -CommandBody ".\.venv\Scripts\python.exe -m control.reminder_scheduler --config configs/controllers.json"
$launched += Start-NamedTerminal -Title "T9 - Dashboard" -CommandBody ".\.venv\Scripts\python.exe -m dashboard.dashboard_backend --config configs/dashboard.json"
Start-Sleep -Seconds 2

# T10-T12
$launched += Start-NamedTerminal -Title "T10 - RPi Simulator" -CommandBody ".\.venv\Scripts\python.exe -m connector.raspberry_pi_connector --config configs/raspberry_pi_connector.json"
$launched += Start-NamedTerminal -Title "T11 - MQTT Watcher" -CommandBody 'mosquitto_sub -h localhost -t "/rehab/patient_001/#" -v'
$launched += Start-NamedTerminal -Title "T12 - Telegram" -CommandBody ".\.venv\Scripts\python.exe -m notification.telegram_bot --config configs/telegram.json"

# Give MQTT + Telegram time to connect before the startup test
Start-Sleep -Seconds 5

# T13 Telegram Startup Test (dedicated script; JSON via stdin / -s — never -m $payload)
$launched += Start-NamedTerminal -Title "T13 - Telegram Startup Test" -CommandBody "& .\scripts\telegram_startup_test.ps1"

# Persist PIDs for targeted stop (only windows launched by this script)
$state = [pscustomobject]@{
    projectRoot = $ProjectRoot
    startedAt   = (Get-Date).ToString("o")
    terminals   = @($launched | ForEach-Object {
            [pscustomobject]@{ title = $_.Title; pid = $_.Pid }
        })
}
$state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $RuntimeStatePath -Encoding UTF8

Write-Host ""
Write-Host "========================================"
Write-Host " SMART REHAB IoT SYSTEM STARTED"
Write-Host "========================================"
Write-Host ""
Write-Host "T1  Mosquitto              MQTT :1883"
Write-Host "T2  System Catalog         REST :8090"
Write-Host "T3  ThingSpeak Adapter     REST :8092"
Write-Host "T4  Vital Signs"
Write-Host "T5  Activity"
Write-Host "T6  Sleep"
Write-Host "T7  Medication"
Write-Host "T8  Reminder Scheduler"
Write-Host "T9  Dashboard              HTTP :8093"
Write-Host "T10 RPi Simulator"
Write-Host "T11 MQTT Watcher"
Write-Host "T12 Telegram"
Write-Host "T13 Telegram Startup Test"
Write-Host ""
Write-Host "Dashboard:"
Write-Host "http://127.0.0.1:8093"
Write-Host ""
Write-Host "Catalog health:"
Write-Host "http://127.0.0.1:8090/health"
Write-Host ""
Write-Host "Adapter health:"
Write-Host "http://127.0.0.1:8092/health"
Write-Host ""
Write-Host "Telegram expected startup message:"
Write-Host "SMART REHAB - we r on now"
Write-Host ""
Write-Host "Launcher state (for STOP): $RuntimeStatePath"
Write-Host "To stop only these windows later, run: .\STOP_SMART_REHAB.bat"
Write-Host ""
