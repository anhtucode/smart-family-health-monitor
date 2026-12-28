$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskLock=Join-Path $taskRoot '.tools/flutter-toolchain.json'
if(-not (Test-Path -LiteralPath $taskLock)) { throw 'Run python tools/bootstrap_flutter.py first.' }
$taskSdk=(Get-Content -LiteralPath $taskLock -Raw | ConvertFrom-Json).sdk
$env:PUB_CACHE=Join-Path $taskRoot '.tools/pub-cache'
$env:CI='true'
$env:DART_SUPPRESS_ANALYTICS='true'
& (Join-Path $taskSdk 'bin/dart.bat') @args
exit $LASTEXITCODE
