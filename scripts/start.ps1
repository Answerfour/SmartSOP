#!/usr/bin/env pwsh
#Requires -Version 5.1
<#
.SYNOPSIS
    SmartSOP 一键启动脚本 — 启动前后端服务
.DESCRIPTION
    启动顺序：后端(8000) → 健康检查 → 前端(3000)
    用法：.\scripts\start.ps1
    可选参数：
      -SkipCheck    跳过依赖检查
      -NoFrontend   仅启动后端
      -NoBackend    仅启动前端
      -Stop         仅停止所有服务
#>

param(
    [switch]$SkipCheck,
    [switch]$NoFrontend,
    [switch]$NoBackend,
    [switch]$Stop
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..").Path
$PythonExe   = Join-Path $ProjectRoot "ai-engine\.venv\Scripts\python.exe"
$BackendPort = 8000
$FrontendPort = 3000
$HealthUrl   = "http://localhost:$BackendPort/health"
$MaxWait     = 30

# ── 颜色定义 ──
$C = @{
    Title   = "Cyan"
    OK      = "Green"
    Warn    = "Yellow"
    Err     = "Red"
    Info    = "Gray"
    Header  = "Magenta"
}

function Write-Step($num, $total, $msg) {
    Write-Host "[$num/$total] " -ForegroundColor $C.Header -NoNewline
    Write-Host $msg -ForegroundColor White
}

function Write-OK($msg) {
    Write-Host "       " -NoNewline
    Write-Host "✓ $msg" -ForegroundColor $C.OK
}

function Write-Err($msg) {
    Write-Host "       " -NoNewline
    Write-Host "✗ $msg" -ForegroundColor $C.Err
}

function Write-Info($msg) {
    Write-Host "       " -NoNewline
    Write-Host $msg -ForegroundColor $C.Info
}

# ── 停止服务函数 ──
function Stop-Services {
    Write-Host "`n正在停止服务..." -ForegroundColor $C.Warn

    foreach ($port in @($BackendPort, $FrontendPort)) {
        $procs = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        foreach ($p in $procs) {
            try {
                Stop-Process -Id $p.OwningProcess -Force -ErrorAction SilentlyContinue
                Write-Info "已停止端口 $port (PID $($p.OwningProcess))"
            } catch { }
        }
    }
    Write-OK "所有服务已停止"
}

# ── 仅停止模式 ──
if ($Stop) {
    Write-Host "`n=== SmartSOP 停止服务 ===" -ForegroundColor $C.Title
    Stop-Services
    exit 0
}

# ── 标题 ──
Clear-Host
Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════════╗" -ForegroundColor $C.Title
Write-Host "║          SmartSOP 工序流程检测系统 — 一键启动           ║" -ForegroundColor $C.Title
Write-Host "╚══════════════════════════════════════════════════════════╝" -ForegroundColor $C.Title
Write-Host ""

# ─────────────────────────────────────
#  1. 环境检查
# ─────────────────────────────────────
Write-Step 1 5 "检查运行环境..."

if (-not $SkipCheck) {
    # Python 虚拟环境
    if (-not (Test-Path $PythonExe)) {
        Write-Err "未找到 Python 虚拟环境: $PythonExe"
        exit 1
    }
    Write-OK "Python 虚拟环境"

    # Node.js
    $nodeCmd = Get-Command node -ErrorAction SilentlyContinue
    if (-not $nodeCmd) {
        Write-Err "未找到 Node.js，请安装 Node.js"
        exit 1
    }
    Write-OK "Node.js ($(& node --version))"

    # 后端入口
    if (-not (Test-Path "$ProjectRoot\app\main.py")) {
        Write-Err "未找到后端入口: app\main.py"
        exit 1
    }
    Write-OK "后端入口 app\main.py"

    # 前端入口
    if (-not (Test-Path "$ProjectRoot\frontend\server.js")) {
        Write-Err "未找到前端服务器: frontend\server.js"
        exit 1
    }
    Write-OK "前端入口 frontend\server.js"

    # Python 依赖检查（快速）
    Write-Info "检查 Python 依赖..."
    $depCheck = & $PythonExe -c "import cv2, torch, fastapi, uvicorn, aiortc; print('OK')" 2>&1
    if ($depCheck -ne "OK") {
        Write-Err "Python 依赖缺失: $depCheck"
        Write-Info "请运行: $PythonExe -m pip install -r requirements.txt"
        exit 1
    }
    Write-OK "Python 依赖 (cv2, torch, fastapi, uvicorn, aiortc)"
} else {
    Write-Info "已跳过依赖检查 (-SkipCheck)"
}
Write-Host ""

# ─────────────────────────────────────
#  2. 清理旧进程
# ─────────────────────────────────────
Write-Step 2 5 "清理旧进程..."

foreach ($port in @($BackendPort, $FrontendPort)) {
    $procs = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($p in $procs) {
        try {
            Stop-Process -Id $p.OwningProcess -Force -ErrorAction SilentlyContinue
            Write-Info "已清理端口 $port 旧进程 (PID $($p.OwningProcess))"
        } catch { }
    }
}
Start-Sleep -Seconds 1
Write-OK "端口已清理"
Write-Host ""

# ─────────────────────────────────────
#  3. 启动后端
# ─────────────────────────────────────
if (-not $NoBackend) {
    Write-Step 3 5 "启动后端服务 (端口 $BackendPort)..."
    Write-Info "模式: serve-only (WebRTC + WebSocket + REST API)"

    $backendProcess = Start-Process -FilePath $PythonExe `
        -ArgumentList "$ProjectRoot\app\main.py", "--serve-only", "--port", $BackendPort `
        -PassThru -NoNewWindow

    Write-Info "等待后端就绪 (PID $($backendProcess.Id))..."
    $waited = 0
    $backendReady = $false

    while ($waited -lt $MaxWait) {
        Start-Sleep -Seconds 1
        $waited++

        # 检查进程是否还在
        if ($backendProcess.HasExited) {
            Write-Err "后端进程已退出 (退出码: $($backendProcess.ExitCode))"
            exit 1
        }

        try {
            $wc = New-Object System.Net.WebClient
            $wc.Encoding = [System.Text.Encoding]::UTF8
            $body = $wc.DownloadString($HealthUrl)
            $health = $body | ConvertFrom-Json
            $backendReady = $true
            Write-OK "后端已就绪 (耗时 $waited 秒)"
            $services = $health.services
            Write-Info "REST API: $(if($services.rest_api){'OK'}else{'FAIL'}) | WebRTC: $(if($services.webrtc){'OK'}else{'FAIL'}) | WebSocket: $(if($services.websocket){'OK'}else{'FAIL'})"
            break
        } catch { }

        Write-Host "`r       等待中... $waited/$MaxWait" -NoNewline -ForegroundColor $C.Info
    }
    Write-Host ""

    if (-not $backendReady) {
        Write-Err "后端启动超时 ($MaxWait 秒)"
        Write-Info "请检查日志输出或尝试手动启动:"
        Write-Info "  $PythonExe $ProjectRoot\app\main.py --serve-only --port $BackendPort"
        exit 1
    }
} else {
    Write-Step 3 5 "跳过后端启动 (-NoBackend)"
}
Write-Host ""

# ─────────────────────────────────────
#  4. 启动前端
# ─────────────────────────────────────
if (-not $NoFrontend) {
    Write-Step 4 5 "启动前端服务 (端口 $FrontendPort)..."

    $frontendProcess = Start-Process -FilePath "node" `
        -ArgumentList "$ProjectRoot\frontend\server.js" `
        -PassThru -NoNewWindow

    Start-Sleep -Seconds 2

    try {
        $wc = New-Object System.Net.WebClient
        $body = $wc.DownloadString("http://localhost:$FrontendPort")
        if ($body.Length -gt 0) {
            Write-OK "前端已就绪 (PID $($frontendProcess.Id))"
        }
    } catch {
        Write-Host ""
        Write-Host "       " -NoNewline
        Write-Host "⚠ 前端可能未正常启动，请检查" -ForegroundColor $C.Warn
    }
} else {
    Write-Step 4 5 "跳过前端启动 (-NoFrontend)"
}
Write-Host ""

# ─────────────────────────────────────
#  5. 启动摘要
# ─────────────────────────────────────
Write-Step 5 5 "服务启动完成！"
Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════════╗" -ForegroundColor $C.OK
Write-Host "║                    服务地址                              ║" -ForegroundColor $C.OK
Write-Host "╠══════════════════════════════════════════════════════════╣" -ForegroundColor $C.OK
Write-Host "║                                                          ║" -ForegroundColor $C.OK
Write-Host "║   前端页面:    http://localhost:$FrontendPort              ║" -ForegroundColor White
Write-Host "║   后端 API:    http://localhost:$BackendPort              ║" -ForegroundColor White
Write-Host "║   健康检查:    http://localhost:$BackendPort/health        ║" -ForegroundColor White
Write-Host "║   API 文档:    http://localhost:$BackendPort/docs         ║" -ForegroundColor White
Write-Host "║   WebSocket:   ws://localhost:$BackendPort/ws/{sid}      ║" -ForegroundColor White
Write-Host "║   WebRTC:      POST http://localhost:$BackendPort/webrtc  ║" -ForegroundColor White
Write-Host "║   引擎控制:    POST http://localhost:$BackendPort/api/v1  ║" -ForegroundColor White
Write-Host "║                /engine/start  |  /engine/stop            ║" -ForegroundColor White
Write-Host "║                                                          ║" -ForegroundColor $C.OK
Write-Host "╠══════════════════════════════════════════════════════════╣" -ForegroundColor $C.OK
Write-Host "║  浏览器打开 http://localhost:$FrontendPort 开始使用        ║" -ForegroundColor Cyan
Write-Host "║  按 Ctrl+C 停止所有服务                                  ║" -ForegroundColor $C.Info
Write-Host "╚══════════════════════════════════════════════════════════╝" -ForegroundColor $C.OK
Write-Host ""

# ── 等待用户中断 ──
try {
    Write-Host "服务运行中... 按 Ctrl+C 停止" -ForegroundColor $C.Info

    # 注册 Ctrl+C 处理
    $null = Register-EngineEvent -SourceIdentifier PowerShell.Exiting -Action {
        Stop-Services
    }

    # 保持进程（监控子进程状态）
    while ($true) {
        Start-Sleep -Seconds 5

        # 检查后端进程
        if (-not $NoBackend -and $backendProcess -and $backendProcess.HasExited) {
            Write-Host ""
            Write-Err "后端进程已退出 (退出码: $($backendProcess.ExitCode))"
            break
        }

        # 检查前端进程
        if (-not $NoFrontend -and $frontendProcess -and $frontendProcess.HasExited) {
            Write-Host ""
            Write-Host "       " -NoNewline
            Write-Host "⚠ 前端进程已退出" -ForegroundColor $C.Warn
        }
    }
} finally {
    Stop-Services
}
