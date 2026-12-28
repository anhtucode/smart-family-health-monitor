param([Parameter(Mandatory=$true)][string]$Serial)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskToolchain=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$taskJava=Join-Path $taskToolchain.java_home 'bin/java.exe'
$taskJar=Join-Path $taskRoot 'backend/target/backend-0.1.0-SNAPSHOT.jar'
$taskOutput=Join-Path $taskRoot ('.runtime/device-enrollments/'+[Guid]::NewGuid().ToString()+'.json')
if(-not (Test-Path -LiteralPath $taskJar)) { throw 'Build backend first.' }
# DATABASE_* must point to an initialized application database. No secrets in arguments.
Push-Location -LiteralPath $taskRoot
try {
    & $taskJava -jar $taskJar '--server.port=0' '--app.mqtt.enabled=false' '--app.monitoring.jobs-enabled=false' '--app.notifications.jobs-enabled=false' '--app.realtime.jobs-enabled=false' '--app.knowledge.jobs-enabled=false' "--app.provision.serial=$Serial" "--app.provision.output=$taskOutput"
    $taskExit=$LASTEXITCODE
} finally { Pop-Location }
exit $taskExit
