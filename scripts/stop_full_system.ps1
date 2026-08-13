#Requires -Version 5.1
<#
.SYNOPSIS
  Stop ONLY SMART_REHAB terminals previously launched by run_full_system.ps1.
  Uses saved PIDs (and optional window-title fallback for those same titles).
  Does not kill unrelated PowerShell/Python processes.
#>
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RuntimeStatePath = Join-Path $ProjectRoot "data\.smart_rehab_launcher.json"

$ExpectedTitles = @(
    "T1 - Mosquitto",
    "T2 - System Catalog",
    "T3 - ThingSpeak Local Adapter",
    "T4 - Vital Signs",
    "T5 - Activity",
    "T6 - Sleep",
    "T7 - Medication",
    "T8 - Reminder Scheduler",
    "T9 - Dashboard",
    "T10 - RPi Simulator",
    "T11 - MQTT Watcher",
    "T12 - Telegram",
    "T13 - Telegram Startup Test"
)

function Stop-ProcessTree([int]$ProcessId) {
    if ($ProcessId -le 0) { return $false }
    $proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }

    # /T = kill child processes started by this terminal (python, mosquitto, etc.)
    & taskkill.exe /PID $ProcessId /T /F 2>$null | Out-Null
    return $true
}

Write-Host "========================================"
Write-Host " SMART REHAB IoT - STOP"
Write-Host "========================================"
Write-Host "Project root: $ProjectRoot"
Write-Host ""

$stopped = @{}
$targets = @()

if (Test-Path -LiteralPath $RuntimeStatePath) {
    try {
        $state = Get-Content -LiteralPath $RuntimeStatePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($state.projectRoot -and ($state.projectRoot -ne $ProjectRoot)) {
            Write-Host "WARNING: Runtime state projectRoot differs from this repo." -ForegroundColor Yellow
            Write-Host "  state: $($state.projectRoot)"
            Write-Host "  this:  $ProjectRoot"
        }
        foreach ($t in @($state.terminals)) {
            if ($null -ne $t.pid) {
                $targets += [pscustomobject]@{ Title = [string]$t.title; Pid = [int]$t.pid; Source = "state-file" }
            }
        }
    }
    catch {
        Write-Host "WARNING: Could not parse launcher state file: $RuntimeStatePath" -ForegroundColor Yellow
        Write-Host $_.Exception.Message -ForegroundColor Yellow
    }
}
else {
    Write-Host "No launcher state file found at:" -ForegroundColor Yellow
    Write-Host "  $RuntimeStatePath"
    Write-Host "Falling back to window-title match for SMART REHAB titles only."
    Write-Host ""
}

# Title fallback: only exact MainWindowTitle match for known SMART REHAB launcher titles
Get-Process -Name powershell, pwsh -ErrorAction SilentlyContinue | ForEach-Object {
    $title = $_.MainWindowTitle
    if ($title -and ($ExpectedTitles -contains $title)) {
        $dup = $false
        foreach ($existing in $targets) {
            if ($existing.Pid -eq $_.Id) { $dup = $true; break }
        }
        if (-not $dup) {
            $targets += [pscustomobject]@{ Title = $title; Pid = $_.Id; Source = "window-title" }
        }
    }
}

if ($targets.Count -eq 0) {
    Write-Host "Nothing to stop: no saved launcher PIDs and no matching titled windows."
    exit 0
}

Write-Host "Stopping $($targets.Count) launcher terminal(s)..."
Write-Host ""

foreach ($target in $targets) {
    $key = $target.Pid
    if ($stopped.ContainsKey($key)) { continue }
    $ok = Stop-ProcessTree -ProcessId $target.Pid
    if ($ok) {
        Write-Host ("Stopped PID {0} ({1}) [{2}]" -f $target.Pid, $target.Title, $target.Source) -ForegroundColor Green
    }
    else {
        Write-Host ("Already gone PID {0} ({1})" -f $target.Pid, $target.Title) -ForegroundColor DarkGray
    }
    $stopped[$key] = $true
}

if (Test-Path -LiteralPath $RuntimeStatePath) {
    Remove-Item -LiteralPath $RuntimeStatePath -Force -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "Removed launcher state file."
}

Write-Host ""
Write-Host "Done. Only SMART REHAB launcher terminals (and their child trees) were targeted."
Write-Host ""
