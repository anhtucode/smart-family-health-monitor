param([ValidateSet('init','start','status','stop')][string]$Action='status',[int]$Port=0)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $taskRoot '.runtime/local-stack')
$taskPython=Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe'
$taskArguments=@((Join-Path $taskRoot 'tools/local_database.py'),$Action)
if($Port -ne 0) { $taskArguments+=@('--port',$Port) }
& $taskPython @taskArguments
exit $LASTEXITCODE
