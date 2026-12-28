param([string]$ConfigFile)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskToolchain=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$taskJar=Join-Path $taskRoot 'backend/target/backend-0.1.0-SNAPSHOT.jar'
if(-not (Test-Path -LiteralPath $taskJar)) { throw 'Build backend first: scripts/maven.ps1 -f backend/pom.xml verify' }
$taskJava=Join-Path $taskToolchain.java_home 'bin/java.exe'
if([string]::IsNullOrWhiteSpace($ConfigFile)) {
    & $taskJava '-Dloader.main=vn.familyhealth.simulator.DeviceSimulator' -cp $taskJar org.springframework.boot.loader.launch.PropertiesLauncher '--help'
} else {
    $taskConfig=(Resolve-Path -LiteralPath $ConfigFile).Path
    & $taskJava '-Dloader.main=vn.familyhealth.simulator.DeviceSimulator' -cp $taskJar org.springframework.boot.loader.launch.PropertiesLauncher $taskConfig
}
exit $LASTEXITCODE
