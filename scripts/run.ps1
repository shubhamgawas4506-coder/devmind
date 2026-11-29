$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent

Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Virtual environment missing."
}

& $python -c "import uvicorn; from backend.core.config import settings; uvicorn.run('backend.main:app', host=settings.host, port=settings.port, workers=1, access_log=False)"

if ($LASTEXITCODE -ne 0) {
    throw "DevMind server exited with an error."
}
