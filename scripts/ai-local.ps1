param([ValidateSet('start','status','stop')][string]$Action='status')
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $taskRoot '.runtime/local-stack')
& (Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe') (Join-Path $taskRoot 'tools/local_ai.py') $Action
exit $LASTEXITCODE
