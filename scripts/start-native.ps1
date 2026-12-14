param(
    [ValidateSet('Start','Stop','Restart','Open')][string]$Action = 'Start',
    [string]$QwenEnvFile,
    [switch]$CheckQwen,
    [int]$WebPort = 4182,
    [int]$ApiPort = 8012
)

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$root = (Get-Location).Path
$runtime = Join-Path $root '.venv'
$python = Join-Path $runtime 'Scripts/python.exe'
$pidFile = Join-Path $runtime 'pathpilot-launch.json'

$openBrowser = $Action -eq 'Open'
if ($openBrowser -and (Test-Path $pidFile)) {
    $tracked = @(Get-Content $pidFile -Raw | ConvertFrom-Json)
    $live = @($tracked | Where-Object {
        $process = Get-Process -Id $_.id -ErrorAction SilentlyContinue
        $process -and $process.StartTime.ToFileTimeUtc().ToString() -eq $_.started
    })
    if ($live.Count -eq 2) {
        Start-Process "http://127.0.0.1:$WebPort/"
        return
    }
    $Action = 'Restart'
}
if (!$QwenEnvFile -and (Test-Path "$runtime/qwen-env-path.txt")) {
    $QwenEnvFile = (Get-Content "$runtime/qwen-env-path.txt" -Raw -Encoding UTF8).Trim()
}

if ($Action -in 'Stop','Restart' -and (Test-Path $pidFile)) {
    foreach ($service in (Get-Content $pidFile -Raw | ConvertFrom-Json)) {
        $process = Get-Process -Id $service.id -ErrorAction SilentlyContinue
        if ($process -and $process.StartTime.ToFileTimeUtc().ToString() -eq $service.started) {
            Stop-Process -Id $service.id
            $process.WaitForExit(5000) | Out-Null
        }
    }
    Remove-Item $pidFile
}
if ($Action -eq 'Stop') { return }
if (Test-Path $pidFile) { throw 'Use -Action Restart to reload the tracked services.' }
if ($WebPort -eq $ApiPort) { throw 'Web and API ports must differ.' }
foreach ($port in $WebPort,$ApiPort) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$port)
    try { $listener.Start() } finally { $listener.Stop() }
}
if (!(Test-Path $python)) { throw 'Create .venv with Python 3.13 and install requirements.txt with constraints-contracts.txt.' }
$node = (Get-Command node -ErrorAction Stop).Source
$vite = Join-Path $root 'frontend/node_modules/vite/bin/vite.js'
if (!(Test-Path $vite)) { throw 'Run npm ci in frontend first.' }
if ($QwenEnvFile) {
    foreach ($line in Get-Content -LiteralPath $QwenEnvFile) {
        if ($line -match '^\s*(QWEN_(?:API_KEY|BASE_URL|MODEL|TIMEOUT|TEMPERATURE))\s*=\s*(.+?)\s*$') {
            [Environment]::SetEnvironmentVariable($Matches[1],$Matches[2].Trim('"').Trim("'"),'Process')
        }
    }
}
$env:PATHPILOT_AI_MODE = 'qwen'
$env:PATHPILOT_AGENT_PROTOCOL = 'native'
$env:PATHPILOT_LOG_AGENT_TRACE = '1'
$env:PATHPILOT_IDENTITY_MODE = 'isolated-dev'
$env:PATHPILOT_DEV_DB = Join-Path $runtime 'pathpilot-local.sqlite'
$env:PATHPILOT_DEV_TOKEN = & $python -c 'import secrets; print(secrets.token_hex(32))'
$env:PATHPILOT_PROXY_TARGET = "http://127.0.0.1:$ApiPort"
$env:VITE_API_MODE = 'api'
$env:VITE_API_BASE_URL = '/api'
& $python -c "from ai.provider import load_dotenv; import os; load_dotenv(); assert all(os.getenv(k) for k in ('QWEN_API_KEY','QWEN_BASE_URL')) and os.getenv('QWEN_MODEL') == 'qwen-plus', 'Configure Qwen credentials, base URL and qwen-plus in .env or -QwenEnvFile'"
if ($LASTEXITCODE) { throw 'Qwen configuration validation failed.' }
if ($CheckQwen) {
    & $python -c "from pathlib import Path; from scripts.member1 import qwen_env_doctor as doctor; doctor.OUT = doctor.REPO_ROOT / Path('.venv/qwen-doctor.json'); raise SystemExit(doctor.main())" --live
}
if (!(Test-Path $env:PATHPILOT_DEV_DB)) {
    & $python -m backend.app.business_http --db $env:PATHPILOT_DEV_DB --phase2
    if ($LASTEXITCODE) { throw 'Database initialization failed.' }
}
& $python -c "import os; from backend.app.db.connection import connect; from backend.app.official_references import seed_official_references; from pathlib import Path; $([Environment]::NewLine)with connect(Path(os.environ['PATHPILOT_DEV_DB'])) as db: seed_official_references(db)"
if ($LASTEXITCODE) { throw 'Official references initialization failed.' }

$env:PATHPILOT_LOCAL_WORKSPACES = '1'
& $python -c "from backend.app.business_http import provision_local; provision_local()"
if ($LASTEXITCODE) { throw 'Local workspace initialization failed.' }

function Wait-Http($url, $headers) {
    for ($attempt=0; $attempt -lt 30; $attempt++) {
        try {
            if ($PSVersionTable.PSVersion.Major -ge 7) {
                return Invoke-RestMethod -Uri $url -Headers $headers -NoProxy -TimeoutSec 2
            }
            return Invoke-RestMethod -Uri $url -Headers $headers -UseBasicParsing -TimeoutSec 2
        } catch { Start-Sleep -Milliseconds 300 }
    }
    throw "Service check failed at $url"
}
$services = @()
try {
    $services += Start-Process $python -ArgumentList @('-m','uvicorn','backend.app.business_http:app','--host','127.0.0.1','--port',$ApiPort) -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$runtime/api-out.log" -RedirectStandardError "$runtime/api.log"
    $null = Wait-Http "$env:PATHPILOT_PROXY_TARGET/health" @{}
    $null = Wait-Http "$env:PATHPILOT_PROXY_TARGET/curricula" @{Authorization="Bearer $env:PATHPILOT_DEV_TOKEN"}
    $env:PATHPILOT_LOCAL_PROXY_TOKEN = $env:PATHPILOT_DEV_TOKEN
    Remove-Item Env:QWEN_API_KEY -ErrorAction SilentlyContinue
    $services += Start-Process $node -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',$WebPort,'--strictPort') -WorkingDirectory "$root/frontend" -WindowStyle Hidden -PassThru -RedirectStandardOutput "$runtime/web-out.log" -RedirectStandardError "$runtime/web.log"
    $null = Wait-Http "http://127.0.0.1:$WebPort/" @{}
    ConvertTo-Json -InputObject @($services | ForEach-Object { @{id=$_.Id;started=$_.StartTime.ToFileTimeUtc().ToString()} }) | Set-Content $pidFile
    "http://127.0.0.1:$WebPort/"
    if ($openBrowser) { Start-Process "http://127.0.0.1:$WebPort/" }
} catch {
    $services | Stop-Process -ErrorAction SilentlyContinue
    throw
}
