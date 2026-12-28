param(
    [ValidateSet('backup','list','verify','drill','stage','plan','repair')]
    [string]$Action='list',
    [ValidatePattern('^\d{8}T\d{6}Z-[0-9a-f]{12}$')]
    [string]$Snapshot
)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'private-runtime.ps1')
foreach ($part in @('.runtime','.runtime/local-stack','.runtime/recovery')) {
    $location=Join-Path $projectRoot $part
    if ((Test-Path -LiteralPath $location) -and ((Get-Item -Force -LiteralPath $location).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Refusing redirected runtime directory.'
    }
}
New-PrivateRuntimeDirectory (Join-Path $projectRoot '.runtime/local-stack')
New-PrivateRuntimeDirectory (Join-Path $projectRoot '.runtime/recovery')
$taskArguments=@((Join-Path $projectRoot 'tools/storage_snapshot.py'),$Action)
if ($Snapshot) { $taskArguments+=$Snapshot }
& (Join-Path $projectRoot '.tools/firmware-venv/Scripts/python.exe') @taskArguments
exit $LASTEXITCODE
