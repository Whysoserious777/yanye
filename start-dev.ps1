param(
    [switch]$Migrate,
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173
)
$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot 'backend'
$web = Join-Path $PSScriptRoot 'web'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$logs = Join-Path $PSScriptRoot '.local'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'

# 使用固定端口，避免前端误连正在运行的其他项目。
foreach ($port in @($ApiPort, $WebPort)) {
    if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
        throw "Port $port is in use. Choose different -ApiPort and -WebPort values."
    }
}
Push-Location $web
try {
    if (!(Test-Path 'node_modules/vite/bin/vite.js')) {
        npm.cmd install --no-audit --no-fund
        if ($LASTEXITCODE) { throw 'npm install failed' }
    }
} finally { Pop-Location }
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
    $api = Start-Process -FilePath $python -WorkingDirectory $backend -WindowStyle Hidden -PassThru -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port',$ApiPort) -RedirectStandardError "$logs/api-$stamp.log"
    Write-Host "API PID $($api.Id)   http://127.0.0.1:$ApiPort/docs"
} finally { Pop-Location }
$oldTarget = $env:API_TARGET
try {
    $env:API_TARGET = "http://127.0.0.1:$ApiPort"
    $ui = Start-Process -FilePath (Get-Command node.exe).Source -WorkingDirectory $web -WindowStyle Hidden -PassThru -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',$WebPort,'--strictPort') -RedirectStandardError "$logs/web-$stamp.log"
} finally { $env:API_TARGET = $oldTarget }
Write-Host "Web PID $($ui.Id)   http://127.0.0.1:$WebPort/"
for ($n=0; $n -lt 40; $n++) {
    if ($api.HasExited -or $ui.HasExited) { break }
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$WebPort/api/v1/health" -TimeoutSec 2
        if ($health.status -eq 'ok') {
            Write-Host "Prototype   http://127.0.0.1:$WebPort/demo"
            return
        }
    } catch { Start-Sleep -Milliseconds 500 }
}
throw "Startup failed. Check .local/*-$stamp.log"
