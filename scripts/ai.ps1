$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExe = Join-Path $projectRoot '.tools/ai-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Create .tools/ai-venv and install ai/requirements.txt first.' }
Push-Location (Join-Path $projectRoot 'ai')
try {
    if ($args.Count -eq 0) {
        & $pythonExe -m uvicorn assistant.app:create_app --factory --host 127.0.0.1 --port 8090 --no-access-log
    } else { & $pythonExe @args }
    exit $LASTEXITCODE
} finally { Pop-Location }
