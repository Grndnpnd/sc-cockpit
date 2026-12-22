# Builds the panel firmware with PlatformIO. Run from PowerShell, not Git Bash.
#   .\build.ps1 run
# Uses `pio` from your PATH, or the copy in $env:SC_PIO_HOME (a folder holding venv\ and core\).
Remove-Item Env:MSYSTEM -ErrorAction SilentlyContinue
$pio = "pio"
$kit = $env:SC_PIO_HOME
if (-not $kit) { $kit = Join-Path $PSScriptRoot "..\..\tools\pio-p4" }
if (Test-Path "$kit\venv\Scripts\pio.exe") {
    $kit = (Resolve-Path $kit).Path
    $env:PLATFORMIO_CORE_DIR = "$kit\core"
    $pio = "$kit\venv\Scripts\pio.exe"
}
Set-Location $PSScriptRoot
& $pio @args
exit $LASTEXITCODE
