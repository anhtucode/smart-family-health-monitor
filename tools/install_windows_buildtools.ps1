$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskTools=Join-Path $taskRoot '.tools'
$taskRuntime=Join-Path $taskRoot '.runtime'
New-Item -ItemType Directory -Force -Path $taskTools,$taskRuntime | Out-Null
$taskVswhere='C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe'
if(Test-Path -LiteralPath $taskVswhere) {
    $taskExisting=& $taskVswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 Microsoft.VisualStudio.Component.VC.CMake.Project -property installationPath
    if($taskExisting) { Write-Output "Compatible C++ tools already installed: $taskExisting"; exit 0 }
}
$taskBootstrap=Join-Path $taskTools 'vs_buildtools.exe'
if(-not (Test-Path -LiteralPath $taskBootstrap)) {
    Invoke-WebRequest -Uri 'https://aka.ms/vs/18/release/vs_BuildTools.exe' -OutFile $taskBootstrap -UseBasicParsing
}
$taskSignature=Get-AuthenticodeSignature -LiteralPath $taskBootstrap
if($taskSignature.Status -ne 'Valid' -or $taskSignature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw 'The Build Tools bootstrapper must have a valid Microsoft signature.' }
$taskInstall=Join-Path $taskTools 'vs-buildtools'
$taskPlan=[ordered]@{
    source='https://aka.ms/vs/18/release/vs_BuildTools.exe'
    sha256=(Get-FileHash -LiteralPath $taskBootstrap -Algorithm SHA256).Hash
    signer=$taskSignature.SignerCertificate.Subject
    install_path=$taskInstall
    workload='Microsoft.VisualStudio.Workload.VCTools'
    include_recommended=$true
    restart_allowed=$false
}
$taskPlan | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRuntime 'windows-buildtools-plan.json') -Encoding UTF8
# Only the C++ build workload is selected. The Microsoft installer also installs
# shared compiler/Windows SDK components outside this project, as required by MSVC.
$taskArguments=@('--quiet','--wait','--norestart','--nocache','--installPath',('"'+$taskInstall+'"'),'--add','Microsoft.VisualStudio.Workload.VCTools','--includeRecommended','--addProductLang','en-US')
$taskProcess=Start-Process -FilePath $taskBootstrap -ArgumentList $taskArguments -WindowStyle Hidden -Wait -PassThru
@{exit_code=$taskProcess.ExitCode; completed_at=(Get-Date).ToUniversalTime().ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskRuntime 'windows-buildtools-result.json') -Encoding UTF8
if($taskProcess.ExitCode -eq 3010) { Write-Output 'C++ Build Tools installed; restart may be required before use. No restart was initiated.'; exit 0 }
if($taskProcess.ExitCode -ne 0) { throw "Build Tools installer exited with code $($taskProcess.ExitCode). Inspect Microsoft installer logs before retrying." }
Write-Output 'C++ Build Tools installation completed. Verify with scripts/flutter.ps1 doctor -v.'
