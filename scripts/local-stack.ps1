param([ValidateSet('start','status','stop')][string]$Action='status')
$ErrorActionPreference='Stop'
# Each controller owns and validates its own project-local processes. A child
# PowerShell keeps its explicit exit code from exiting this orchestrator early.
$taskControllers=@('database','ollama','mqtt','ai-local','backend')
if($Action -eq 'stop') { [Array]::Reverse($taskControllers) }
foreach($taskController in $taskControllers) {
    Write-Host "[$taskController] $Action"
    & powershell.exe -NoProfile -File (Join-Path $PSScriptRoot "$taskController.ps1") -Action $Action
    if($LASTEXITCODE -ne 0) {
        throw "Controller $taskController failed. Previously started services are retained for inspection; no unrelated processes were stopped."
    }
}
