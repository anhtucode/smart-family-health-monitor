param([switch]$Simulator,[switch]$Check)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.tools/firmware-venv/Scripts/python.exe'
$output = Join-Path $project 'output'
$release = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $output 'windows-release.json') | ConvertFrom-Json
if ($release.folder -notmatch '^Windows-x64(-[a-z0-9_]+)?$' -or $release.executable -ne 'family_health.exe' -or
    $release.origin -ne 'https://localhost:8443' -or !$release.first_frame_verified) {
    throw 'Invalid Windows release. See docs/windows.md.'
}
$folder = Join-Path $output $release.folder
if ((Get-Item -LiteralPath $folder).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected release folder.' }
$executable = Join-Path $folder 'family_health.exe'
foreach ($required in @('family_health.exe','flutter_windows.dll','data/app.so','data/icudtl.dat','data/flutter_assets/assets/local-ca.pem')) {
    if (!$release.artifacts.PSObject.Properties[$required]) { throw "Missing release item $required" }
}
foreach ($item in $release.artifacts.PSObject.Properties) {
    $file = [IO.Path]::GetFullPath((Join-Path $folder $item.Name))
    if (!$file.StartsWith($folder+'\',[StringComparison]::OrdinalIgnoreCase) -or
        (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $item.Value) {
        throw "Windows package mismatch. Rebuild first. File $($item.Name)"
    }
}
Write-Host 'Dang khoi dong dich vu cuc bo. Vui long doi...'
& powershell.exe -NoProfile -File (Join-Path $PSScriptRoot 'local-stack.ps1') -Action start | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Local stack failed. See docs/local-runtime.md.' }
if ((Get-FileHash -LiteralPath (Join-Path $output 'local-ca.pem')).Hash -ne $release.ca_sha256) {
    throw 'Local certificate changed. See docs/windows.md to rebuild.'
}
if ($Check) {
    $test = Start-Process -FilePath $executable -ArgumentList '--check-startup' -WorkingDirectory $folder -WindowStyle Hidden -PassThru
    if (!$test.WaitForExit(60000) -or $test.ExitCode -ne 0) { throw 'First frame failed.' }
    Write-Host 'PASS package checksums, local services and Windows startup.'
} else {
    # User-facing application, intentionally visible when opened from the launcher.
    Start-Process -FilePath $executable -WorkingDirectory $folder -WindowStyle Normal
}
if ($Simulator) {
    $extra = @()
    if ($Check) { $extra += '--check' }
    & $python (Join-Path $project 'tools/windows_simulator.py') @extra
    if ($LASTEXITCODE -ne 0) { throw 'Simulator failed. See docs/windows.md.' }
}
