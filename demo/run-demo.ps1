# AEGIS 90-Second Live Demonstration Runner (PowerShell)
param(
    [double]$Speed = 2.0
)

$PSScriptRoot_Parent = Resolve-Path "$PSScriptRoot/.."
Set-Location $PSScriptRoot_Parent

Write-Host ">>> Starting AEGIS 90-Second Autonomous SRE Live Demo..." -ForegroundColor Cyan
if (Test-Path ".venv/Scripts/python.exe") {
    & ".venv/Scripts/python.exe" "demo/demo_runner.py" $Speed
} else {
    python "demo/demo_runner.py" $Speed
}
