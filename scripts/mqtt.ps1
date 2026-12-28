param([ValidateSet('start','status','stop','enroll')][string]$Action='status',[string]$Enrollment)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
New-PrivateRuntimeDirectory (Join-Path $taskRoot '.runtime/local-stack')
$taskArguments=@((Join-Path $taskRoot 'tools/local_mqtt.py'),$Action)
if($Enrollment) { $taskArguments+=@('--enrollment',$Enrollment) }
& (Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe') @taskArguments
exit $LASTEXITCODE
