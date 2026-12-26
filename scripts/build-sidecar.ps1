$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed." }
uv run python scripts/build_sidecar.py @args
if ($LASTEXITCODE -ne 0) { throw "Sidecar build failed." }
