$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskPython=Join-Path $env:LOCALAPPDATA 'Programs/Python/Python313/python.exe'
$taskVenv=Join-Path $taskRoot '.tools/firmware-venv'
foreach($taskDirectory in @('.tools','.runtime')) { $null=New-Item -ItemType Directory -Path (Join-Path $taskRoot $taskDirectory) -Force }
if(-not (Test-Path -LiteralPath (Join-Path $taskVenv 'Scripts/python.exe'))) {
    & $taskPython -m venv $taskVenv
    if($LASTEXITCODE -ne 0) { throw 'Could not create firmware Python environment.' }
}
& (Join-Path $taskVenv 'Scripts/python.exe') -m pip install --disable-pip-version-check --index-url https://pypi.org/simple 'platformio==6.2.0' 'esp-idf-nvs-partition-gen==0.4.0' --report (Join-Path $taskRoot '.runtime/firmware-pip-install.json')
exit $LASTEXITCODE
