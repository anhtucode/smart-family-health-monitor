$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$nativePython = Join-Path $env:LOCALAPPDATA 'Programs/Python/Python313/python.exe'
if (-not (Test-Path -LiteralPath $nativePython)) {
    throw 'CPython 3.13 x64 is required. Create .tools/ai-venv with that interpreter; MSYS Python is not supported by the Windows wheel lock.'
}
$venvPython = Join-Path $projectRoot '.tools/ai-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    & $nativePython -m venv (Join-Path $projectRoot '.tools/ai-venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create project-local Python environment.' }
}
& $venvPython -m pip install --disable-pip-version-check --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r (Join-Path $projectRoot 'ai/requirements.txt')
exit $LASTEXITCODE
