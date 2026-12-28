$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskToolchain=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$env:JAVA_HOME=$taskToolchain.java_home
$env:PATH=(Join-Path $env:JAVA_HOME 'bin')+[IO.Path]::PathSeparator+$env:PATH
$env:ANDROID_HOME=Join-Path $taskRoot '.tools/android-sdk'
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME
$env:ANDROID_USER_HOME=Join-Path $taskRoot '.tools/android-user'
$env:ANDROID_AVD_HOME=Join-Path $taskRoot '.tools/android-avd'
$env:GRADLE_USER_HOME=Join-Path $taskRoot '.tools/gradle'
$taskManager=Join-Path $env:ANDROID_HOME 'cmdline-tools/24.0/bin/android.exe'
if(-not (Test-Path -LiteralPath $taskManager)) { throw 'Prepare the project SDK after accepting its license.' }
$taskPackages=@()
foreach($taskArgument in $args) {
    if($taskArgument -in @('--install','--channel=0')) { continue }
    if($taskArgument.StartsWith('-')) { throw 'This project helper supports stable SDK installation only.' }
    $taskPackages+= $taskArgument.Replace(';','/')
}
if($taskPackages.Count -eq 0) { throw 'Specify the SDK packages from the reviewed plan.' }
& $taskManager --no-metrics "--sdk=$env:ANDROID_HOME" sdk install --no-downgrade @taskPackages
exit $LASTEXITCODE
