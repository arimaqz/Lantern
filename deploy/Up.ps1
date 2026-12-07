$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $Root
python scripts/compose_up.py @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
