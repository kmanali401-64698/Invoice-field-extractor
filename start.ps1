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
Write-Host ""
Write-Host "  Invoice extractor: open http://localhost:8000 in your browser."
Write-Host "  (Uvicorn prints http://0.0.0.0:8000 below: that is the address it listens"
Write-Host "   on, meaning every network interface, not a page you can open.)"
Write-Host ""
# Open the page automatically once the service answers (set NO_BROWSER=1 to skip).
Start-Process -WindowStyle Hidden -FilePath $venvPython -ArgumentList "scripts\open_browser.py"

# 0.0.0.0 so the service is also reachable from outside a container or VM.
& $venvPython -m uvicorn app.main:app --host 0.0.0.0 --port 8000
