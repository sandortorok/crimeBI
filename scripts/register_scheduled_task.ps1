param(
    [string]$TaskName = "crimeBI Daily ETL",
    [string]$StartTime = "02:00",
    [string]$Years = "2024"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PipelineScript = Join-Path $ProjectRoot "scripts\run_pipeline.ps1"
$Argument = "-NoProfile -ExecutionPolicy Bypass -File `"$PipelineScript`" -Years `"$Years`""

schtasks /Create `
    /TN $TaskName `
    /TR "powershell.exe $Argument" `
    /SC DAILY `
    /ST $StartTime `
    /F | Out-Host

Write-Host "Scheduled task registered: $TaskName at $StartTime"
