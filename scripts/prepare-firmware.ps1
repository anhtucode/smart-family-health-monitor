param([Parameter(Mandatory=$true)][string]$ConfigFile)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskPython=Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe'
if(-not (Test-Path -LiteralPath $taskPython)) { throw 'Run tools/bootstrap_firmware.ps1 first.' }
$taskConfig=(Resolve-Path -LiteralPath $ConfigFile).Path
$taskOutput=Join-Path $taskRoot ('.runtime/firmware-provisioning/'+[Guid]::NewGuid().ToString())
$null=New-Item -ItemType Directory -Path $taskOutput
# Remove inherited read access before writing any secret bytes.
$taskAcl=New-Object Security.AccessControl.DirectorySecurity
$taskAcl.SetAccessRuleProtection($true,$false)
$taskUser=[Security.Principal.WindowsIdentity]::GetCurrent().User
$taskAcl.SetOwner($taskUser)
foreach($taskIdentity in @($taskUser,(New-Object Security.Principal.SecurityIdentifier('S-1-5-18')))) {
    $taskRule=New-Object Security.AccessControl.FileSystemAccessRule($taskIdentity,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
    $taskAcl.AddAccessRule($taskRule)
}
Set-Acl -LiteralPath $taskOutput -AclObject $taskAcl
& $taskPython (Join-Path $taskRoot 'tools/prepare_firmware.py') --config $taskConfig --out $taskOutput
if($LASTEXITCODE -ne 0) { throw 'NVS preparation failed; no hardware was changed.' }
Write-Output ('Private firmware configuration: '+$taskOutput)
