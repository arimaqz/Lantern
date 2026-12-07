param([string]$DataDirectory='')
$ErrorActionPreference='Stop'
$Root=Split-Path $PSScriptRoot -Parent
$Social=if($DataDirectory){[IO.Path]::GetFullPath($DataDirectory)}else{Join-Path $Root '.local\social'}
New-Item -ItemType Directory -Force -Path $Social | Out-Null
$Identity=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $Social /inheritance:r /grant:r "${Identity}:(OI)(CI)F" | Out-Null
if($LASTEXITCODE -ne 0){throw 'Cannot restrict local X credential permissions'}
$env:PYTHONPATH=Join-Path $Root 'backend\src'
$env:LANTERN_DATABASE_URL_FILE=Join-Path $Root '.local\runtime_url'
$env:LANTERN_SOCIAL_DIR=$Social
& (Join-Path $Root 'backend\.venv\Scripts\python.exe') -m lantern.jobs.x_credentials
