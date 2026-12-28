param([ValidateSet('start','restart','status','stop','renew-tls')][string]$Action='status')
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $taskRoot '.runtime/local-stack')
& (Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe') (Join-Path $taskRoot 'tools/local_backend.py') $Action
exit $LASTEXITCODE
