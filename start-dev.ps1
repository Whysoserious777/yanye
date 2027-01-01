# 本地开发 · 在 Windows 上启动研页工作台
param(
    [switch]$Migrate,
    [int]$ApiPort = 8000,
    [int]$AgentPort = 8100,
    [int]$WebPort = 5173
)
$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot 'backend'
$web = Join-Path $PSScriptRoot 'web'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$logs = Join-Path $PSScriptRoot '.local'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'

# Windows 保留的端口不会显示在监听列表中，启动前实际尝试绑定。
function Test-LocalPort([int]$Port) {
    $probe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try {
        $probe.Start()
        return $true
    } catch [Net.Sockets.SocketException] {
        return $false
    } finally { $probe.Stop() }
}
if (!$PSBoundParameters.ContainsKey('WebPort') -and !(Test-LocalPort $WebPort)) {
    Write-Host "Port $WebPort unavailable. Trying 15173."
    $WebPort = 15173
}
if (@(@($ApiPort, $WebPort, $AgentPort) | Select-Object -Unique).Count -ne 3) {
    throw 'Choose distinct -ApiPort, -WebPort and -AgentPort values.'
}
foreach ($port in @($ApiPort, $WebPort, $AgentPort)) {
    if (!(Test-LocalPort $port)) {
        throw "Port $port unavailable. Check -ApiPort, -WebPort and -AgentPort."
    }
}
$agent = Join-Path $PSScriptRoot 'search_agent'
foreach ($dir in @('search_mcp', 'search_agent')) {
    uv sync --locked --project (Join-Path $PSScriptRoot $dir)
    if ($LASTEXITCODE) { throw "uv sync failed: $dir" }
}
Push-Location $web
try {
    if (!(Test-Path 'node_modules/vite/bin/vite.js')) {
        npm.cmd install --no-audit --no-fund
        if ($LASTEXITCODE) { throw 'npm install failed' }
    }
} finally { Pop-Location }
$oldAgentPort = $env:SEARCH_AGENT_PORT
$started = @()
try {
    Push-Location $backend
    try {
        if (!(Test-Path $python)) {
            uv sync --locked
            if ($LASTEXITCODE) { throw 'uv sync failed' }
        }
        # 只自动初始化默认本机开发库，远程数据库需要明确选择迁移。
        if ($Migrate -or (!$env:DATABASE_URL -and !(Test-Path '.env'))) {
            & $python -m alembic upgrade head
            if ($LASTEXITCODE) { throw 'Database migration failed' }
        }
        & $python -c "from app.main import health; health()"
        if ($LASTEXITCODE) { throw 'Database not ready. Check backend/.env and migrations.' }
        $env:SEARCH_AGENT_PORT = "$AgentPort"
        $search = Start-Process -FilePath (Join-Path $agent '.venv\Scripts\python.exe') -WorkingDirectory $agent -WindowStyle Hidden -PassThru -ArgumentList @('-m','agent') -RedirectStandardOutput "$logs/search-out-$stamp.log" -RedirectStandardError "$logs/search-$stamp.log"
        $started += $search
        Write-Host "Search PID $($search.Id)   http://127.0.0.1:$AgentPort/health"
        $api = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port',$ApiPort) -RedirectStandardOutput "$logs/api-out-$stamp.log" -RedirectStandardError "$logs/api-$stamp.log"
        $started += $api
        $worker = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru -ArgumentList @('-m','app.workers.main') -RedirectStandardOutput "$logs/worker-out-$stamp.log" -RedirectStandardError "$logs/worker-$stamp.log"
        $started += $worker
        Write-Host "Worker PID $($worker.Id)"
        Write-Host "API PID $($api.Id)   http://127.0.0.1:$ApiPort/docs"
    } finally {
        $env:SEARCH_AGENT_PORT = $oldAgentPort
        Pop-Location
    }
    $oldTarget = $env:API_TARGET
    try {
        $env:API_TARGET = "http://127.0.0.1:$ApiPort"
        $ui = Start-Process -FilePath (Get-Command node.exe).Source -WorkingDirectory $web -WindowStyle Hidden -PassThru -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',$WebPort,'--strictPort') -RedirectStandardOutput "$logs/web-out-$stamp.log" -RedirectStandardError "$logs/web-$stamp.log"
        $started += $ui
    } finally { $env:API_TARGET = $oldTarget }
    Write-Host "Web PID $($ui.Id)   http://127.0.0.1:$WebPort/"
    for ($n=0; $n -lt 40; $n++) {
        if ($worker.HasExited -or $api.HasExited -or $ui.HasExited -or $search.HasExited) { break }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$WebPort/api/v1/health" -TimeoutSec 2
            $searchHealth = Invoke-RestMethod -Uri "http://127.0.0.1:$AgentPort/health" -TimeoutSec 2
            if ($health.status -eq 'ok' -and $searchHealth) {
                Write-Host "Prototype   http://127.0.0.1:$WebPort/demo"
                return
            }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    throw "Startup failed. Check .local/*-$stamp.log"
} catch {
    foreach ($proc in $started) {
        if (!$proc.HasExited) {
            # 只处理本次启动且仍在运行的父进程及其子进程。
            & "$env:SystemRoot\System32\taskkill.exe" /PID $proc.Id /T /F | Out-Null
            if ($LASTEXITCODE -ne 0 -and !$proc.HasExited) {
                Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            }
        }
    }
    throw
}
