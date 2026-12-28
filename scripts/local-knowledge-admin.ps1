param(
    [Parameter(Mandatory=$true)][string]$Email,
    [ValidateSet('status','grant','revoke')][string]$Mode='status'
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory -Path (Join-Path $root '.runtime/local-stack')
& (Join-Path $root '.tools/firmware-venv/Scripts/python.exe') (Join-Path $root 'tools/local_knowledge_admin.py') $Mode "--email=$Email"
exit $LASTEXITCODE
