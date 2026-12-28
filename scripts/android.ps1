param(
    [ValidateSet('build-debug','doctor','plan')][string]$Action='doctor',
    [string]$FirebaseConfig,
    [string]$Origin,
    [switch]$TrustProjectCa,
    [switch]$VerificationOnly
)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskLock=Join-Path $taskRoot '.tools/android-toolchain.json'
if(-not (Test-Path -LiteralPath $taskLock)) { throw 'Android SDK is not prepared. Review the SDK license and run the guarded bootstrap first.' }
$taskSdk=Get-Content -LiteralPath $taskLock -Raw | ConvertFrom-Json
$taskJava=Get-Content -LiteralPath (Join-Path $taskRoot '.tools/toolchain.json') -Raw | ConvertFrom-Json
$env:JAVA_HOME=$taskJava.java_home
$env:PATH=(Join-Path $env:JAVA_HOME 'bin')+[IO.Path]::PathSeparator+$env:PATH
$env:ANDROID_HOME=$taskSdk.sdk_path
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME
$env:ANDROID_USER_HOME=Join-Path $taskRoot '.tools/android-user'
$env:ANDROID_AVD_HOME=Join-Path $taskRoot '.tools/android-avd'
$env:GRADLE_USER_HOME=Join-Path $taskRoot '.tools/gradle'
if($Action -eq 'doctor') {
    Push-Location -LiteralPath (Join-Path $taskRoot 'client')
    try { & (Join-Path $PSScriptRoot 'flutter.ps1') doctor -v; $taskExit=$LASTEXITCODE }
    finally { Pop-Location }
} else {
    $taskArguments=@((Join-Path $taskRoot 'tools/build_android.py'))
    if($Origin) { $taskArguments+=@('--origin',$Origin) }
    if($TrustProjectCa) { $taskArguments+='--trust-project-ca' }
    if($VerificationOnly) { $taskArguments+='--verification-only' }
    if($FirebaseConfig) { $taskArguments+=@('--firebase-config',[IO.Path]::GetFullPath($FirebaseConfig)) }
    if($Action -eq 'plan') { $taskArguments+='--plan' }
    & (Join-Path $taskRoot '.tools/firmware-venv/Scripts/python.exe') @taskArguments
    $taskExit=$LASTEXITCODE
}
exit $taskExit
