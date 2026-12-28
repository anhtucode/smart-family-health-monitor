$ErrorActionPreference='Stop'
$taskRealRoot=[IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot)).TrimEnd('\')
$taskRoot=$taskRealRoot
$taskDrive=$null
$taskLocationPushed=$false
$taskExit=1
if(-not (Test-Path -LiteralPath (Join-Path $taskRealRoot '.tools/firmware-venv/Scripts/python.exe'))) { throw 'Run tools/bootstrap_firmware.ps1 first.' }
# Temporary DOS drive alias only. It keeps SDK extraction/build paths below MAX_PATH
# without Registry changes, moving data, or installing a system-wide compiler.
$taskSubst=Join-Path $env:WINDIR 'System32/subst.exe'
try {
foreach($taskLetter in @('R','S','T','U','V','W','X','Y','Z','Q','P')) {
    $taskCandidate="${taskLetter}:\"
    if([Environment]::GetLogicalDrives() -contains $taskCandidate) { continue }
    & $taskSubst "${taskLetter}:" $taskRealRoot
    if($LASTEXITCODE -eq 0) { $taskDrive=$taskLetter;$taskRoot=$taskCandidate;break }
}
if($null -eq $taskDrive) { throw 'No unused temporary drive letter is available for the ESP32 SDK.' }
$taskPython=Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe'
$env:PLATFORMIO_CORE_DIR=Join-Path $taskRoot '.tools/platformio'
$env:PLATFORMIO_BUILD_CACHE_DIR=Join-Path $taskRoot '.tools/platformio-cache'
$env:IDF_TOOLS_PATH=Join-Path $taskRoot '.tools/esp-idf-tools'
$env:PLATFORMIO_SETTING_ENABLE_TELEMETRY='no'
$env:PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL='0'
Push-Location -LiteralPath (Join-Path $taskRoot 'firmware')
    $taskLocationPushed=$true
    $taskRunner=Join-Path $taskRoot 'tools/run_platformio.py'
    if($args.Count -eq 0) { & $taskPython $taskRunner run } else { & $taskPython $taskRunner @args }
    $taskExit=$LASTEXITCODE
} finally {
    if($taskLocationPushed) { Pop-Location }
    foreach($taskLine in (& $taskSubst)) {
        $taskPrefix="${taskDrive}:\: => "
        if($taskLine.StartsWith($taskPrefix,[StringComparison]::OrdinalIgnoreCase)) {
            $taskTarget=[IO.Path]::GetFullPath($taskLine.Substring($taskPrefix.Length).Trim()).TrimEnd('\')
            if($taskTarget.Equals($taskRealRoot,[StringComparison]::OrdinalIgnoreCase)) { & $taskSubst "${taskDrive}:" /D }
        }
    }
}
exit $taskExit
