$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskToolchain=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$taskGradle=Get-Content -LiteralPath (Join-Path $taskRoot 'tools/gradle-runtime.json') -Raw | ConvertFrom-Json
$taskJar=Join-Path $taskRoot 'client/android/gradle/wrapper/gradle-wrapper.jar'
if((Get-FileHash -LiteralPath $taskJar -Algorithm SHA256).Hash.ToLowerInvariant() -ne $taskGradle.wrapper_jar_sha256) { throw 'Run tools/prepare_gradle.py to verify the official Gradle wrapper.' }
$env:JAVA_HOME=$taskToolchain.java_home
$env:PATH=(Join-Path $env:JAVA_HOME 'bin')+[IO.Path]::PathSeparator+$env:PATH
$env:GRADLE_USER_HOME=Join-Path $taskRoot '.tools/gradle'
Push-Location -LiteralPath (Join-Path $taskRoot 'client/android')
try {
    & (Join-Path $taskRoot 'client/android/gradlew.bat') @args
    $taskExit=$LASTEXITCODE
} finally { Pop-Location }
exit $taskExit
