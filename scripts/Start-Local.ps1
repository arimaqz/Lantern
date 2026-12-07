param([switch]$NoBrowser, [switch]$SkipBootstrap, [switch]$LocalOnly, [switch]$Rebuild, [int]$RunSeconds=0, [ValidateRange(1024,65535)][int]$Port=8080)
$ErrorActionPreference='Stop'
$Root=Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $Root
function Test-BackendVenv([string]$VenvPython) {
  if(-not (Test-Path -LiteralPath $VenvPython)){return $false}
  $CfgPath=Join-Path (Split-Path -Parent (Split-Path -Parent $VenvPython)) 'pyvenv.cfg'
  if(-not (Test-Path -LiteralPath $CfgPath)){return $false}
  $PyHome=$null; $PyExecutable=$null
  foreach($Line in Get-Content -LiteralPath $CfgPath){
    if($Line -match '^home\s*=\s*(.+)$'){$PyHome=$Matches[1].Trim()}
    if($Line -match '^executable\s*=\s*(.+)$'){$PyExecutable=$Matches[1].Trim()}
  }
  if($PyExecutable -and (Test-Path -LiteralPath $PyExecutable)){return $true}
  if($PyHome -and (Test-Path -LiteralPath (Join-Path $PyHome 'python.exe'))){return $true}
  return $false
}
function Show-BackendVenvRepair([string]$Interpreter){
  $Uv=Join-Path $Root '.local\tools\Scripts\uv.exe'
  Write-Host 'Backend virtualenv is broken or missing its base interpreter.'
  Write-Host "Repair: & `"$Uv`" sync --project backend --frozen --all-groups --python `"$Interpreter`""
}
function Test-ToolPython([string]$Exe){
  if(-not (Test-Path -LiteralPath $Exe)){return $false}
  try {
    & $Exe -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,12) else 1)" 2>$null
    return $LASTEXITCODE -eq 0
  } catch {
    return $false
  }
}
function Resolve-BootstrapPython(){
  $Candidates=@()
  if($env:LANTERN_PYTHON){$Candidates += $env:LANTERN_PYTHON}
  $Candidates += Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
  $UvRoot=Join-Path $env:APPDATA 'uv\python'
  if(Test-Path -LiteralPath $UvRoot){
    foreach($Dir in Get-ChildItem -LiteralPath $UvRoot -Directory -Filter 'cpython-3.12*'){
      $Candidates += Join-Path $Dir.FullName 'python.exe'
    }
  }
  $UvCmd=Get-Command uv -ErrorAction SilentlyContinue
  if($UvCmd){
    try {
      $Found=(& $UvCmd.Source python find 3.12 --no-python-downloads 2>$null | Select-Object -Last 1)
      if($Found){$Candidates += $Found.Trim()}
    } catch {}
  }
  foreach($Name in @('python3.12','python','python3')){
    $Cmd=Get-Command $Name -ErrorAction SilentlyContinue
    if($Cmd){$Candidates += $Cmd.Source}
  }
  foreach($Candidate in ($Candidates | Select-Object -Unique)){
    if(Test-ToolPython $Candidate){return $Candidate}
  }
  throw 'Install Python 3.12 or set LANTERN_PYTHON to its executable'
}
function Ensure-ToolsVenv(){
  param([string]$Bootstrap)
  & $Bootstrap -m venv .local\tools
  if($LASTEXITCODE -ne 0){throw 'Tools virtualenv creation failed'}
  & $ToolPython -m pip install --cache-dir "$Local\pip-cache" uv==0.9.5
  if($LASTEXITCODE -ne 0){throw 'uv installation failed'}
}
function Get-PortInUseMessage([int]$ListenPort){
  $Message="Port $ListenPort is already in use."
  try{
    $Conn=Get-NetTCPConnection -LocalPort $ListenPort -State Listen -ErrorAction SilentlyContinue|Select-Object -First 1
    if($Conn -and $Conn.OwningProcess){
      $Proc=Get-Process -Id $Conn.OwningProcess -ErrorAction SilentlyContinue
      if($Proc){$Message+=" Listening process: $($Proc.ProcessName) (PID $($Proc.Id))."}
    }
  }catch{}
  $Message+=" Try: .\scripts\Start-Local.ps1 -Port 8081"
  return $Message
}
function Show-PostgresStartupFailure([string]$ErrLog){
  Write-Host 'PostgreSQL did not start or exited during startup.'
  if(Test-Path -LiteralPath $ErrLog){
    Write-Host "Last lines of $ErrLog :"
    Get-Content -LiteralPath $ErrLog -Tail 15|ForEach-Object {Write-Host $_}
    $Body=(Get-Content -LiteralPath $ErrLog -Raw)
    if($Body -match 'checkpoint|PANIC'){
      Write-Host 'The embedded database cluster in .local/pgdata may be damaged.'
      Write-Host 'Stop Lantern, delete the .local/pgdata folder, and run Start-Local again.'
      Write-Host 'That discards local articles and reading state in this checkout.'
    }
  }else{
    Write-Host "No log at $ErrLog yet."
  }
}
$Local=Join-Path $Root '.local'
$PortProbe=[Net.Sockets.TcpClient]::new()
$PortBusy=$false
try{$PortBusy=$PortProbe.ConnectAsync('127.0.0.1',$Port).Wait(500)}catch{}finally{$PortProbe.Dispose()}
if($PortBusy){throw (Get-PortInUseMessage $Port)}
$StartedPostgres=$false
New-Item -ItemType Directory -Force -Path $Local | Out-Null
$LocalOnlyFile=Join-Path $Local 'local-only'
if($LocalOnly){[IO.File]::WriteAllText($LocalOnlyFile,'1')}
$UseLocalOnly=(Test-Path -LiteralPath $LocalOnlyFile) -and ((Get-Content -LiteralPath $LocalOnlyFile -Raw).Trim() -eq '1')
if($UseLocalOnly){$env:LANTERN_LOCAL_ONLY='1'}else{Remove-Item Env:LANTERN_LOCAL_ONLY -ErrorAction SilentlyContinue}
# All generated data, credentials, logs, caches and dependency installs stay in this project.
$Identity=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $Local /inheritance:r /grant:r "${Identity}:(OI)(CI)F" | Out-Null
if($LASTEXITCODE -ne 0){throw 'Unable to restrict local data permissions'}
$env:npm_config_cache=Join-Path $Local 'npm-cache'
$env:UV_CACHE_DIR=Join-Path $Local 'uv-cache'
$env:UV_PYTHON_INSTALL_DIR=Join-Path $Local 'python'
$NodeDir=$env:LANTERN_NODE
if(-not $NodeDir){
  $BundledNode=Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin'
  if(Test-Path (Join-Path $BundledNode 'node.exe')){$NodeDir=$BundledNode}
}
if($NodeDir){$env:PATH="$NodeDir;$env:PATH"}
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if(-not $nodeCmd){throw 'Node.js is required. Install Node.js 20.19+ (or 22.12+/24+) or set LANTERN_NODE to its bin directory.'}
$nodeVersion = (& node -v) -replace '^v',''
$nodeParts = $nodeVersion.Split('.')
$nodeMajor = [int]$nodeParts[0]
$nodeMinor = if($nodeParts.Length -gt 1){[int]$nodeParts[1]}else{0}
if($nodeMajor -lt 20){throw "Node.js 20.19+ required (found v$nodeVersion). Set LANTERN_NODE to a current runtime."}
if($nodeMajor -eq 20 -and $nodeMinor -lt 19){
  Write-Warning "Node.js v$nodeVersion is older than Vite's 20.19 recommendation. The build continues; upgrade when you can."
}
if($nodeMajor -lt 24){
  Write-Warning "Node.js v$nodeVersion is below the recommended Node 24 line. Set LANTERN_NODE to a Node 24 bin directory when you can."
}
$NpmQuiet=@('--loglevel=error')
$Python=Join-Path $Root 'backend\.venv\Scripts\python.exe'
$ToolPython=Join-Path $Local 'tools\Scripts\python.exe'
if(-not (Test-ToolPython $ToolPython)){
  if(Test-Path -LiteralPath (Join-Path $Local 'tools')){Remove-Item -Recurse -Force (Join-Path $Local 'tools')}
  if(Test-Path -LiteralPath (Join-Path $Root 'backend\.venv')){Remove-Item -Recurse -Force (Join-Path $Root 'backend\.venv')}
  $Bootstrap=Resolve-BootstrapPython
  Ensure-ToolsVenv -Bootstrap $Bootstrap
}
& .local\tools\Scripts\uv.exe sync --project backend --frozen --all-groups --python $ToolPython
if($LASTEXITCODE -ne 0){throw 'Python dependency synchronization failed'}
if(-not (Test-BackendVenv $Python)){
  Show-BackendVenvRepair $ToolPython
  throw 'Backend virtualenv is invalid'
}
if(-not(Test-Path tooling\node_modules\@embedded-postgres\windows-x64\native\bin\postgres.exe)){
  npm @NpmQuiet ci --prefix tooling --ignore-scripts
  if($LASTEXITCODE -ne 0){throw 'PostgreSQL tooling install failed'}
}
$FrontendLock=Join-Path $Root 'frontend\package-lock.json'
$FrontendModules=Join-Path $Root 'frontend\node_modules'
$FrontendDist=Join-Path $Root 'frontend\dist\index.html'
$NeedFrontendSetup=$Rebuild -or -not ((Test-Path -LiteralPath $FrontendLock) -and (Test-Path -LiteralPath $FrontendModules) -and (Test-Path -LiteralPath $FrontendDist))
if($NeedFrontendSetup){
  npm @NpmQuiet ci --prefix frontend --ignore-scripts
  if($LASTEXITCODE -ne 0){throw 'Frontend dependency install failed'}
  if($env:PROCESSOR_ARCHITECTURE -match '64'){
    npm @NpmQuiet install --prefix frontend '@rolldown/binding-win32-x64-msvc@1.2.15' --no-save --no-fund | Out-Null
    if($LASTEXITCODE -ne 0){throw 'Frontend rolldown binding install failed'}
  }
  npm @NpmQuiet --prefix frontend run build
  if($LASTEXITCODE -ne 0){throw 'Frontend build failed'}
}
$Bin=Join-Path $Root 'tooling\node_modules\@embedded-postgres\windows-x64\native\bin'
$Data=Join-Path $Local 'pgdata'
$Config=Join-Path $Local 'db-config.json'
$PostgresErrLog=Join-Path $Local 'postgres.err.log'
$PostgresServer=$null
$Processes=@()
try{
if(-not(Test-Path $Config)){
  & $Python -c "import json,secrets,pathlib; pathlib.Path('.local/db-config.json').write_text(json.dumps({'owner':secrets.token_urlsafe(40),'runtime':secrets.token_urlsafe(40)}))"
}
if(-not(Test-Path (Join-Path $Data 'PG_VERSION'))){
  $Secrets=Get-Content $Config -Raw | ConvertFrom-Json
  [IO.File]::WriteAllText((Join-Path $Local 'init-password'),$Secrets.owner)
  try {
    & (Join-Path $Bin 'initdb.exe') -D .local\pgdata -U lantern_owner --pwfile=.local\init-password --auth=scram-sha-256 --encoding=UTF8 --locale=C
    if($LASTEXITCODE -ne 0){throw 'PostgreSQL initialization failed'}
  } finally {
    Remove-Item -LiteralPath (Join-Path $Local 'init-password') -ErrorAction SilentlyContinue
  }
}
& (Join-Path $Bin 'pg_ctl.exe') -D $Data status | Out-Null
if($LASTEXITCODE -ne 0){
  $PostgresServer=Start-Process -FilePath (Join-Path $Bin 'postgres.exe') -ArgumentList '-D .local/pgdata -h 127.0.0.1 -p 55433' -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$Local\postgres.out.log" -RedirectStandardError $PostgresErrLog
  $StartedPostgres=$true
  Start-Sleep -Milliseconds 1500
  if($PostgresServer.HasExited){
    Show-PostgresStartupFailure $PostgresErrLog
    throw 'PostgreSQL did not start'
  }
}
# This Postgres build has no pg_isready. A process listing is not enough:
# crash recovery accepts TCP while SQL still returns "the database system is starting up".
$PostgresReady=$false
for($Attempt=0;$Attempt -lt 120;$Attempt++){
  if($PostgresServer -and $PostgresServer.HasExited){
    Show-PostgresStartupFailure $PostgresErrLog
    throw 'PostgreSQL exited during startup'
  }
  try {
    & $Python -c "import json; from pathlib import Path; from urllib.parse import quote; import psycopg; s=json.loads(Path('.local/db-config.json').read_text(encoding='utf-8')); psycopg.connect('postgresql://lantern_owner:'+quote(s['owner'])+'@127.0.0.1:55433/postgres', connect_timeout=2).close()" 2>$null
    if($LASTEXITCODE -eq 0){$PostgresReady=$true;break}
  } catch {}
  Start-Sleep -Milliseconds 500
}
if(-not $PostgresReady){
  Show-PostgresStartupFailure $PostgresErrLog
  throw 'PostgreSQL did not accept connections'
}
$env:PYTHONPATH=Join-Path $Root 'backend\src'
& $Python scripts\init_local.py
if($LASTEXITCODE -ne 0){throw 'Migration and role initialization failed'}
$env:LANTERN_DATABASE_URL_FILE=Join-Path $Local 'runtime_url'
Remove-Item Env:LANTERN_MAINTENANCE_DATABASE_URL_FILE -ErrorAction SilentlyContinue
$env:LANTERN_ORIGIN="http://127.0.0.1:$Port"
$SocialDir=Join-Path $Local 'social'
if(Test-Path (Join-Path $SocialDir 'gateway_key')){
  $env:LANTERN_SOCIAL_DIR=$SocialDir
  $env:LANTERN_RSSHUB_KEY_FILE=Join-Path $SocialDir 'gateway_key'
  $RsshubUrlFile=Join-Path $Local 'social\rsshub_url'
  if(-not $env:LANTERN_RSSHUB_URL -and (Test-Path $RsshubUrlFile)){
    $env:LANTERN_RSSHUB_URL=(Get-Content $RsshubUrlFile -Raw).Trim()
  }
  if(-not $env:LANTERN_RSSHUB_URL){$env:LANTERN_RSSHUB_URL='http://127.0.0.1:1200'}
}
& $Python -c "from lantern.db import engine; from lantern.db.schema import users; import sqlalchemy as s; c=engine().connect(); raise SystemExit(0 if c.scalar(s.select(s.func.count()).select_from(users)) else 2)"
if($LASTEXITCODE -eq 2 -and -not $SkipBootstrap -and -not $UseLocalOnly){
  & $Python -m lantern.cli create-admin --generate (Join-Path $Local 'first-login.txt')
  if($LASTEXITCODE -ne 0){throw 'Admin setup failed'}
}
  $Probe=[Net.Sockets.TcpClient]::new()
  $Occupied=$false
  try{$Occupied=$Probe.ConnectAsync('127.0.0.1',$Port).Wait(500)}catch{}finally{$Probe.Dispose()}
  if($Occupied){throw (Get-PortInUseMessage $Port)}
  $Commands=[ordered]@{
    api="-m uvicorn lantern.api.main:app --host 127.0.0.1 --port $Port --no-access-log"
    scheduler='-m lantern.jobs.worker scheduler'
    ingest='-m lantern.jobs.worker poll'
    'source-checks'='-m lantern.jobs.worker source-checks'
    briefing='-m lantern.jobs.worker briefing'
    catalog='-m lantern.jobs.worker catalog'
    ai='-m lantern.jobs.worker summary'
    'x-auth'='-m lantern.jobs.x_credentials'
  }
  foreach($Name in $Commands.Keys){
    $Command=$Commands[$Name]
    $Processes+=Start-Process -FilePath $Python -ArgumentList $Command -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$Local\$Name.out.log" -RedirectStandardError "$Local\$Name.err.log"
  }
  $Ready=$false
  for($Attempt=0;$Attempt -lt 30;$Attempt++){
    try{$Health=Invoke-RestMethod "$env:LANTERN_ORIGIN/api/v1/health/ready" -TimeoutSec 2;if($Health.status -eq 'ready'){$Ready=$true;break}}catch{}
    Start-Sleep -Milliseconds 500
  }
  if(-not $Ready){throw 'Lantern did not become ready. Inspect .local/api.err.log'}
  if(@($Processes | Where-Object {$_.HasExited}).Count -gt 0){throw 'A Lantern process exited. Inspect .local/*.err.log'}
  if($UseLocalOnly){Write-Host 'Local-only mode is on. Lantern opens without a password, and People stays off.'}
  Write-Host "Lantern is ready at $env:LANTERN_ORIGIN. Leave this terminal open."
  if(-not $NoBrowser){Start-Process $env:LANTERN_ORIGIN}
  if($RunSeconds -gt 0){Start-Sleep -Seconds $RunSeconds}else{Read-Host 'Press Enter to stop Lantern' | Out-Null}
}finally{
  foreach($Process in $Processes){Stop-Process -Id $Process.Id -ErrorAction SilentlyContinue}
  if($StartedPostgres){ & (Join-Path $Bin 'pg_ctl.exe') -D .local/pgdata -m fast stop }
}




