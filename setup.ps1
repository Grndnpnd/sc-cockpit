# One-time setup. Run it again after a game patch: it refreshes the game's schema and fetches new ships.
#   powershell -ExecutionPolicy Bypass -File setup.ps1 [-SkipShips]
param([switch]$SkipShips)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"

function Invoke-Step($what, $arguments) {
    Write-Host "`n== $what" -ForegroundColor Cyan
    & $py @arguments
    if ($LASTEXITCODE -ne 0) { Write-Host "Stopped: '$what' failed. The reason is in the lines above." -ForegroundColor Red; exit 1 }
}

if (-not (Test-Path $py)) {
    Write-Host "== Making a private Python environment (.venv)" -ForegroundColor Cyan
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { python -m venv .venv }
    if (-not (Test-Path $py)) { Write-Host "Install Python 3.10 or newer from python.org, then run this again." -ForegroundColor Red; exit 1 }
}
Invoke-Step "Installing Python packages" @("-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", "requirements.txt")
Invoke-Step "Reading the telemetry schema from your copy of Star Citizen" @("tools\update_proto.py")
if (-not $SkipShips) {
    Invoke-Step "Downloading ship pictures from FleetYards.net (about 13 MB, a few minutes)" @("tools\get_ships.py")
}
Invoke-Step "Making the panel pictures" @("tools\make_ships.py")
Write-Host "`nReady. Flash the panel (docs\FLASHING.md) or use a tablet (README.md), then double-click start.bat." -ForegroundColor Green
