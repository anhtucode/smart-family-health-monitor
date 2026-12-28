$ErrorActionPreference='Stop'
$projectRoot=Split-Path $PSScriptRoot -Parent
$lock=Join-Path $projectRoot '.tools/toolchain.json'
if(-not (Test-Path -LiteralPath $lock)) {throw 'Run python tools/bootstrap.py first.'}
$config=Get-Content -Raw $lock | ConvertFrom-Json
if(-not (Test-Path -LiteralPath $config.maven -PathType Leaf)) {throw 'The project Maven executable is missing.'}
$env:JAVA_HOME=$config.java_home
$repository=Join-Path $projectRoot '.tools/m2'
$taskPreviousPreference=$ErrorActionPreference
try {
    # Windows PowerShell converts redirected native stderr into ErrorRecords.
    # JVM warnings remain visible; Maven's actual exit code decides success.
    $ErrorActionPreference='Continue'
    & $config.maven '-s' (Join-Path $PSScriptRoot 'maven-settings.xml') "-Dmaven.repo.local=$repository" @args
    $taskMavenExit=$LASTEXITCODE
} finally { $ErrorActionPreference=$taskPreviousPreference }
exit $taskMavenExit
