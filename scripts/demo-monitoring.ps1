param([switch]$ViewOnly)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.tools/firmware-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Prepare the project runtime first. See docs/local-runtime.md.'
}
if (-not $ViewOnly) {
    & powershell.exe -NoProfile -File (Join-Path $PSScriptRoot 'local-stack.ps1') -Action start
    if ($LASTEXITCODE -ne 0) { throw 'Could not start the project services.' }
    & $python (Join-Path $projectRoot 'tools/live_monitoring_check.py')
    if ($LASTEXITCODE -ne 0) { throw 'Monitoring failed. The prior HTML was not updated.' }
}
& $python (Join-Path $projectRoot 'tools/monitoring_demo.py')
if ($LASTEXITCODE -ne 0) { throw 'No matching verified screenshots. Run the demo again without -ViewOnly.' }
Write-Host (Join-Path $projectRoot 'output/Demo_Giam_sat.html')
