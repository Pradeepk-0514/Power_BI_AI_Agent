$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $projectRoot "backend"
$venvDir = Join-Path $projectRoot ".venv"
$python = Join-Path $venvDir "Scripts\python.exe"

Set-Location $projectRoot

if (-not (Test-Path $python)) {
    Write-Host "Creating virtual environment..."
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pythonCommand) {
        $pythonCommand = Get-Command py -ErrorAction SilentlyContinue
    }
    if (-not $pythonCommand) {
        throw "Python was not found. Install Python 3.11 or later and add it to PATH."
    }
    & $pythonCommand.Source -m venv $venvDir
}

Write-Host "Installing backend dependencies..."
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $backendDir "requirements.txt")

Set-Location $backendDir
Write-Host ""
Write-Host "Starting API at http://127.0.0.1:8000"
Write-Host "API docs: http://127.0.0.1:8000/docs"
Write-Host ""

& $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
