# Install dependencies (into .venv) and start the service on port 8000.
# Usage (Windows PowerShell):  powershell -ExecutionPolicy Bypass -File start.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$venvPython = ".\.venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    # "python" can be the Microsoft Store placeholder, so prefer the py launcher.
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
    else { python -m venv .venv }
    if (-not (Test-Path $venvPython)) { throw "Could not create .venv: install Python 3.10 or newer." }
}

& $venvPython -m pip --version *> $null
if ($LASTEXITCODE -ne 0) { & $venvPython -m ensurepip --upgrade *> $null }
& $venvPython -m pip install --quiet --disable-pip-version-check -r requirements.txt
& $venvPython -m uvicorn app.main:app --host 0.0.0.0 --port 8000
