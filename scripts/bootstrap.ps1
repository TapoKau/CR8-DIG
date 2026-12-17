# Run from a new clone, not from the OneDrive working tree.
# No data is removed, and Git branches or hosting settings are not changed.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed: $Executable (exit $LASTEXITCODE)"
    }
}

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Invoke-Checked "python" @("-m", "venv", ".venv")
}
$version = & $VenvPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
# Match dependencies to the actual interpreter; do not silently install another Python.
$requirements = if ($version -eq "3.12") { "requirements-dev.txt" } else { "requirements.txt" }
Invoke-Checked $VenvPython @("-m", "pip", "install", "-r", $requirements)
Invoke-Checked $VenvPython @("-m", "pytest", "tests", "-q")
Invoke-Checked $VenvPython @("-m", "src.demo_index")

Push-Location (Join-Path $Root "frontend")
try {
    Invoke-Checked "npm.cmd" @("ci")
    Invoke-Checked "npm.cmd" @("run", "build")
} finally {
    Pop-Location
}
Write-Host "Local build verified. Start the API and frontend in separate terminals."
Write-Host "API: .\.venv\Scripts\python.exe -m uvicorn src.api.app:app --reload --no-access-log"
Write-Host "Frontend: cd frontend; npm run dev"
