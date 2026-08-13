#Requires -Version 5.1
<#
.SYNOPSIS
  Publish one valid JSON Telegram startup reminder (stdin / mosquitto_pub -s).
#>
$ErrorActionPreference = "Stop"

Write-Host "========================================"
Write-Host " SMART REHAB TELEGRAM STARTUP TEST"
Write-Host "========================================"
Write-Host ""
Write-Host "Waiting for services..."
Start-Sleep -Seconds 1
Write-Host ""
Write-Host "Publishing startup notification..."
Write-Host ""

$payload = @{
    patientId = "patient_001"
    priority  = 1
    message   = "SMART REHAB - we r on now"
} | ConvertTo-Json -Compress

Write-Host "Payload JSON:"
Write-Host $payload
Write-Host ""
Write-Host "Expected Telegram message:"
Write-Host "SMART REHAB - we r on now"
Write-Host ""

$payload | mosquitto_pub -h localhost -t "/rehab/patient_001/notifications/reminder" -s
if ($LASTEXITCODE -eq 0) {
    Write-Host "Test sent." -ForegroundColor Green
}
else {
    Write-Host "ERROR: mosquitto_pub failed with exit code $LASTEXITCODE" -ForegroundColor Red
}
Write-Host ""
Write-Host "This window can stay open. Check Telegram for: SMART REHAB - we r on now"
