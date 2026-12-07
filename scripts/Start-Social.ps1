param([switch]$NoBuild, [switch]$PrepareOnly, [string]$DataDirectory = '', [ValidateRange(1024, 65535)][int]$GatewayPort = 0)
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
$Social = if ($DataDirectory) { [IO.Path]::GetFullPath($DataDirectory) } else { Join-Path $Root '.local\social' }
$env:LANTERN_SOCIAL_DIR = $Social
New-Item -ItemType Directory -Force -Path $Social | Out-Null
$Identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $Social /inheritance:r /grant:r "${Identity}:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cannot restrict social-service configuration permissions' }
$GatewayKey = Join-Path $Social 'gateway_key'
if (-not (Test-Path $GatewayKey)) {
    $Bytes = New-Object byte[] 32
    $Rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $Rng.GetBytes($Bytes) } finally { $Rng.Dispose() }
    [IO.File]::WriteAllText($GatewayKey, [Convert]::ToBase64String($Bytes))
}
$TwitterKey = Join-Path $Social 'twitter_auth_token'
if (-not (Test-Path $TwitterKey)) { [IO.File]::WriteAllText($TwitterKey, '') }

function Test-LoopbackPortBindable([int]$Port) {
    $Listener = $null
    try {
        $Listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
        $Listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($Listener) { $Listener.Stop() }
    }
}

function Test-DockerEngine {
    $outFile = [IO.Path]::GetTempFileName()
    $errFile = [IO.Path]::GetTempFileName()
    try {
        $ping = Start-Process -FilePath 'docker' -ArgumentList 'version', '--format', '{{.Server.Version}}' -NoNewWindow -PassThru -Wait:$false -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        $done = $ping.WaitForExit(15000)
        if (-not $done) {
            Stop-Process -Id $ping.Id -Force -ErrorAction SilentlyContinue
            return $false, 'Docker did not respond within 15 seconds (Docker Desktop may be stopped or hung).'
        }
        $outRaw = Get-Content $outFile -Raw -ErrorAction SilentlyContinue
        $errRaw = Get-Content $errFile -Raw -ErrorAction SilentlyContinue
        $err = if ($errRaw) { $errRaw.Trim() } else { '' }
        $exitCode = if ($null -ne $ping.ExitCode) { $ping.ExitCode } elseif ($outRaw) { 0 } else { 1 }
        if ($exitCode -ne 0 -or $err -match '500 Internal Server Error|error during connect|Cannot connect|pipe') {
            if (-not $err) { $err = 'Docker server unreachable.' }
            return $false, ($err -replace '\s+', ' ')
        }
        return $true, ''
    } finally {
        Remove-Item $outFile, $errFile -Force -ErrorAction SilentlyContinue
    }
}

if ($PrepareOnly) {
    Write-Host "Prepared $Social (gateway_key and twitter_auth_token). RSSHub was not started."
    Write-Host 'Start Docker Desktop, then run scripts/Start-Social.ps1 without -PrepareOnly.'
    exit 0
}

$ok, $reason = Test-DockerEngine
if (-not $ok) {
    Write-Error @"
Docker engine is not usable, so the RSSHub social stack cannot start.

$reason

Telegram and X sources in Lantern need RSSHub on a loopback gateway (default http://127.0.0.1:1200). RSS feeds work without it.

Try:
  1. Open Docker Desktop and wait until it shows Running (whale icon steady).
  2. If it stays broken: Docker Desktop → Troubleshoot → Restart Docker Desktop.
  3. Re-run: .\scripts\Start-Social.ps1

Gateway files are already in $Social. To create them without Docker: .\scripts\Start-Social.ps1 -PrepareOnly
After RSSHub is up, restart Lantern (Start-Local.ps1) so workers pick up LANTERN_RSSHUB_KEY_FILE and rsshub_url.
"@
}

if ($GatewayPort -le 0) {
    $GatewayPort = 1200
    if (-not (Test-LoopbackPortBindable $GatewayPort)) {
        $GatewayPort = 8120
        if (-not (Test-LoopbackPortBindable $GatewayPort)) {
            throw 'Loopback ports 1200 and 8120 are unavailable (Windows may reserve low ports for Hyper-V). Pass -GatewayPort with a free port.'
        }
        Write-Host "Port 1200 is not bindable on this host; using loopback port $GatewayPort for the RSSHub gateway."
    }
}
$RsshubUrl = "http://127.0.0.1:$GatewayPort"
[IO.File]::WriteAllText((Join-Path $Social 'rsshub_url'), $RsshubUrl)
$env:LANTERN_SOCIAL_GATEWAY_PORT = "$GatewayPort"

$Compose = Join-Path $Root 'deploy\compose.social.yaml'
docker compose -f $Compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Social service configuration failed' }
if ($NoBuild) { docker compose -f $Compose up -d } else { docker compose -f $Compose up -d --build }
if ($LASTEXITCODE -ne 0) { throw 'Social services failed to start' }
docker compose -f $Compose restart rsshub
if ($LASTEXITCODE -ne 0) { throw 'RSSHub restart failed' }
Write-Host "Social gateway started at $RsshubUrl. Restart Lantern (Start-Local.ps1) so workers use this URL."
Write-Host 'Configure X authentication in Lantern under Sources > X. The local credential manager reloads RSSHub after saving.'
