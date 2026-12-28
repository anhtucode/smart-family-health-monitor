param([ValidateSet('start','status','pull-models','stop')][string]$Action='status')
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $taskRoot '.runtime/local-stack')
& (Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe') (Join-Path $taskRoot 'tools/local_ollama.py') $Action
exit $LASTEXITCODE
