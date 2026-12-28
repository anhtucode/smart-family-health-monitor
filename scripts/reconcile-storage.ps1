$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $projectRoot '.runtime/local-stack')
& (Join-Path $projectRoot '.tools/firmware-venv/Scripts/python.exe') (Join-Path $projectRoot 'tools/reconcile_storage.py')
exit $LASTEXITCODE
