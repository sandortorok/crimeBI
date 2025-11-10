# Update paths in config.yaml for D: drive
# This script ensures all paths use D:\crimeBI as base directory

$ErrorActionPreference = "Stop"
$configFile = 'D:\crimeBI\config\config.yaml'

# Backup original config
$backupFile = "$configFile.backup_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
if (Test-Path $configFile) {
    Copy-Item $configFile $backupFile -Force
    Write-Host "✓ Backup created: $backupFile" -ForegroundColor Green
}

# Read config
$content = Get-Content $configFile -Raw

# Replace any C: drive references with D: drive
$content = $content -replace 'C:/[^"'']*?/crimeBI', 'D:/crimeBI'
$content = $content -replace 'C:\\[^"'']*?\\crimeBI', 'D:/crimeBI'

# Ensure all relative paths are converted to absolute D: paths
$content = $content -replace '(?<!D:/)(?<!/)data_lake/', 'D:/crimeBI/data_lake/'
$content = $content -replace '(?<!D:/)(?<!/)nibrs_downloads', 'D:/crimeBI/nibrs_downloads'
$content = $content -replace '(?<!D:/)(?<!/)logs/', 'D:/crimeBI/logs/'
$content = $content -replace '(?<!D:/)(?<!/)config/', 'D:/crimeBI/config/'

# Save updated config
Set-Content $configFile $content -Force -Encoding UTF8
Write-Host '✓ Config updated for D: drive' -ForegroundColor Green

# Verify the changes
$updatedContent = Get-Content $configFile -Raw
if ($updatedContent -match 'C:/|C:\\') {
    Write-Host '⚠ Warning: Some C: drive references still exist!' -ForegroundColor Yellow
} else {
    Write-Host '✓ All C: drive references removed successfully' -ForegroundColor Green
}
