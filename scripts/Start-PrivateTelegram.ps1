param([string]$Username='admin',[switch]$Setup,[switch]$Disconnect)
$ErrorActionPreference='Stop'
$Root=Split-Path $PSScriptRoot -Parent
$Tools=Join-Path $Root '.local\telegram-tools'
$Python=Join-Path $Tools 'Scripts\python.exe'
$Private=Join-Path $Root '.local\private-telegram'
New-Item -ItemType Directory -Force -Path $Private | Out-Null
$Identity=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $Private /inheritance:r /grant:r "${Identity}:(OI)(CI)F" | Out-Null
if($LASTEXITCODE -ne 0){throw 'Cannot protect Telegram credentials'}
if(-not(Test-Path $Python)){
  & (Join-Path $Root 'backend\.venv\Scripts\python.exe') -m venv $Tools
}
$Marker=Join-Path $Tools 'installed.lock.sha256'
$LockHash=(Get-FileHash -Algorithm SHA256 (Join-Path $Root 'backend\requirements-telegram.lock')).Hash
if(-not(Test-Path $Marker) -or (Get-Content -LiteralPath $Marker -Raw).Trim() -ne $LockHash){
  & $Python -m pip install --require-hashes -r (Join-Path $Root 'backend\requirements-telegram.lock')
  if($LASTEXITCODE -ne 0){throw 'Private Telegram dependency installation failed'}
  Set-Content -LiteralPath $Marker -Value $LockHash
}
$env:PYTHONPATH=Join-Path $Root 'backend\src'
$env:LANTERN_DATABASE_URL_FILE=Join-Path $Root '.local\runtime_url'
$env:LANTERN_TELEGRAM_DIR=$Private
if($Setup -or $Disconnect){
  $ArgsList=@((Join-Path $Root 'scripts\telegram_setup.py'),'--username',$Username)
  if($Disconnect){$ArgsList+='--disconnect'}
  & $Python @ArgsList
}else{ & $Python -m lantern.jobs.telegram_worker }
