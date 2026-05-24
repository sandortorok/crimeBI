# ============================================================
# CrimeBI - Demo Screen Recorder
# Usage: .\scripts\record_demo.ps1
# Stop recording: press Q in this window (or Ctrl+C)
# ============================================================

$FFMPEG = "C:\Users\mpete\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
$OUTPUT_DIR = "$PSScriptRoot\..\demo_output"
$TIMESTAMP  = Get-Date -Format "yyyy-MM-dd_HH-mm"
$OUTPUT     = "$OUTPUT_DIR\crimeBI_demo_$TIMESTAMP.mp4"

# Ensure output directory exists
New-Item -ItemType Directory -Force -Path $OUTPUT_DIR | Out-Null

Write-Host ""
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  CrimeBI Demo Recorder" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Output : $OUTPUT" -ForegroundColor Green
Write-Host "  URL    : http://localhost:8501" -ForegroundColor Green
Write-Host ""
Write-Host "  INSTRUCTIONS:" -ForegroundColor Yellow
Write-Host "  1. Switch to the browser NOW (alt+tab)" -ForegroundColor White
Write-Host "  2. Navigate through each dashboard page" -ForegroundColor White
Write-Host "  3. Come back here and press Q to stop" -ForegroundColor White
Write-Host ""

# 3-second countdown so you can switch to browser
Write-Host "Starting in..." -ForegroundColor Yellow
3..1 | ForEach-Object { Write-Host "  $_..." -ForegroundColor Yellow; Start-Sleep 1 }
Write-Host "  RECORDING!" -ForegroundColor Red
Write-Host ""

# ffmpeg: capture full 1920x1080 desktop, 30fps, H.264, browser-compatible
& $FFMPEG `
    -f gdigrab `
    -framerate 30 `
    -video_size 1920x1080 `
    -i desktop `
    -c:v libx264 `
    -preset slow `
    -crf 18 `
    -pix_fmt yuv420p `
    -movflags +faststart `
    "$OUTPUT"

Write-Host ""
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  Recording saved to:" -ForegroundColor Green
Write-Host "  $OUTPUT" -ForegroundColor White
Write-Host "=========================================" -ForegroundColor Cyan
