param(
    [string]$Years = "2024",
    [switch]$SkipExtract,
    [switch]$SkipCensus
)

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "USA Crime Intelligence ETL pipeline"
Write-Host "Project root: $ProjectRoot"
Write-Host "Years: $Years"

if (-not $SkipExtract) {
    python src\etl\etl_01_extract.py --years $Years
}

python src\etl\etl_02_clean.py
python src\etl\etl_03_transform.py

if ($SkipCensus) {
    python src\etl\etl_04_enrich.py --years $Years --skip-census
} else {
    python src\etl\etl_04_enrich.py --years $Years
}

python src\etl\etl_05_load_marts.py
python src\etl\etl_06_validate.py

Write-Host "ETL pipeline finished."
