param([Parameter(Mandatory=$true)][string]$Email,[Parameter(Mandatory=$true)][ValidateSet('grant','revoke')][string]$Mode)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskToolchain=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$taskJava=Join-Path $taskToolchain.java_home 'bin/java.exe'
$taskJar=Join-Path $taskRoot 'backend/target/backend-0.1.0-SNAPSHOT.jar'
if(-not (Test-Path -LiteralPath $taskJar)) { throw 'Build backend first.' }
# Uses DATABASE_* from the trusted operator environment. No credential in arguments.
Push-Location -LiteralPath $taskRoot
try {
    & $taskJava -jar $taskJar '--server.port=0' '--app.mqtt.enabled=false' '--app.monitoring.jobs-enabled=false' '--app.notifications.jobs-enabled=false' '--app.realtime.jobs-enabled=false' '--app.knowledge.jobs-enabled=false' "--app.knowledge-admin.email=$Email" "--app.knowledge-admin.mode=$Mode"
    $taskExit=$LASTEXITCODE
} finally { Pop-Location }
exit $taskExit
