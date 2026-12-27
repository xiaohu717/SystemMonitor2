$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Backend = Join-Path $Root "backend"
Set-Location $Backend

$env:SERVE_FRONTEND = "false"
$env:HOST = "127.0.0.1"
$env:PORT = "5000"

& (Join-Path $Backend ".venv\Scripts\waitress-serve.exe") --listen=127.0.0.1:5000 --threads=8 wsgi:app