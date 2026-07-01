@echo off
chcp 65001 >nul 2>&1
setlocal enabledelayedexpansion
title SmartSOP - 一键启动服务

:: ============================================================
::  SmartSOP 一键启动脚本
::  启动顺序：后端(8000) → 健康检查 → 前端(3000)
::  用法：双击运行 或 命令行执行 scripts\start.bat
:: ============================================================

set "PROJECT_ROOT=%~dp0.."
set "PYTHON_EXE=%PROJECT_ROOT%\ai-engine\.venv\Scripts\python.exe"
set "BACKEND_PORT=8000"
set "FRONTEND_PORT=3000"
set "HEALTH_URL=http://localhost:%BACKEND_PORT%/health"
set "MAX_WAIT=30"

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║          SmartSOP 工序流程检测系统 — 一键启动           ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

:: ─────────────────────────────────────
::  1. 环境检查
:: ─────────────────────────────────────
echo [1/5] 检查运行环境...

if not exist "%PYTHON_EXE%" (
    echo [错误] 未找到 Python 虚拟环境: %PYTHON_EXE%
    echo        请先创建虚拟环境或检查路径
    goto :error_exit
)
echo        Python: OK

where node >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Node.js，请安装 Node.js
    goto :error_exit
)
echo        Node.js: OK

if not exist "%PROJECT_ROOT%\app\main.py" (
    echo [错误] 未找到后端入口: app\main.py
    goto :error_exit
)
echo        后端入口: OK

if not exist "%PROJECT_ROOT%\frontend\server.js" (
    echo [错误] 未找到前端服务器: frontend\server.js
    goto :error_exit
)
echo        前端入口: OK
echo.

:: ─────────────────────────────────────
::  2. 清理旧进程
:: ─────────────────────────────────────
echo [2/5] 清理旧进程...

:: 检查并杀掉 8000 端口的旧进程
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%BACKEND_PORT% " ^| findstr "LISTENING"') do (
    echo        发现端口 %BACKEND_PORT% 旧进程 PID=%%a，正在终止...
    taskkill /PID %%a /F >nul 2>&1
    timeout /t 1 /nobreak >nul
)

:: 检查并杀掉 3000 端口的旧进程
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%FRONTEND_PORT% " ^| findstr "LISTENING"') do (
    echo        发现端口 %FRONTEND_PORT% 旧进程 PID=%%a，正在终止...
    taskkill /PID %%a /F >nul 2>&1
    timeout /t 1 /nobreak >nul
)

echo        端口已清理
echo.

:: ─────────────────────────────────────
::  3. 启动后端 (serve-only 模式)
:: ─────────────────────────────────────
echo [3/5] 启动后端服务 (端口 %BACKEND_PORT%)...
echo        模式: serve-only (WebRTC + WebSocket + REST API)

start "" /B "%PYTHON_EXE%" "%PROJECT_ROOT%\app\main.py" --serve-only --port %BACKEND_PORT%

:: 等待后端启动（轮询健康检查）
echo        等待后端就绪...
set "WAIT_COUNT=0"
:wait_backend
timeout /t 1 /nobreak >nul
set /a WAIT_COUNT+=1

if %WAIT_COUNT% geq %MAX_WAIT% (
    echo [错误] 后端启动超时（%MAX_WAIT% 秒），请检查日志
    goto :error_exit
)

:: 尝试健康检查
curl -s -o nul -w "%%{http_code}" "%HEALTH_URL%" > "%TEMP%\smartsop_health.tmp" 2>nul
set /p HTTP_CODE=<"%TEMP%\smartsop_health.tmp" 2>nul
del "%TEMP%\smartsop_health.tmp" >nul 2>&1

if "%HTTP_CODE%"=="200" (
    echo        后端已就绪 ^(耗时 %WAIT_COUNT% 秒^)
    goto :backend_ready
)

:: curl 可能不可用，用 PowerShell 备选
powershell -Command "try { $r = Invoke-WebRequest -Uri '%HEALTH_URL%' -UseBasicParsing -TimeoutSec 2; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel% equ 0 (
    echo        后端已就绪 ^(耗时 %WAIT_COUNT% 秒^)
    goto :backend_ready
)

echo        等待中... %WAIT_COUNT%/%MAX_WAIT%
goto :wait_backend

:backend_ready
echo.

:: ─────────────────────────────────────
::  4. 启动前端
:: ─────────────────────────────────────
echo [4/5] 启动前端服务 (端口 %FRONTEND_PORT%)...

start "" /B node "%PROJECT_ROOT%\frontend\server.js"

:: 等待前端启动
timeout /t 2 /nobreak >nul

:: 检查前端是否就绪
powershell -Command "try { $r = Invoke-WebRequest -Uri 'http://localhost:%FRONTEND_PORT%' -UseBasicParsing -TimeoutSec 3; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel% equ 0 (
    echo        前端已就绪
) else (
    echo        [警告] 前端可能未正常启动，请手动检查
)
echo.

:: ─────────────────────────────────────
::  5. 启动完成摘要
:: ─────────────────────────────────────
echo [5/5] 服务启动完成！
echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║                    服务地址                              ║
echo ╠══════════════════════════════════════════════════════════╣
echo ║                                                          ║
echo ║   前端页面:    http://localhost:%FRONTEND_PORT%              ║
echo ║   后端 API:    http://localhost:%BACKEND_PORT%              ║
echo ║   健康检查:    http://localhost:%BACKEND_PORT%/health        ║
echo ║   API 文档:    http://localhost:%BACKEND_PORT%/docs         ║
echo ║   WebSocket:   ws://localhost:%BACKEND_PORT%/ws/{sid}      ║
echo ║   WebRTC:      POST http://localhost:%BACKEND_PORT%/webrtc  ║
echo ║   引擎启动:    POST http://localhost:%BACKEND_PORT%/api/v1  ║
echo ║                /engine/start                              ║
echo ║                                                          ║
echo ╠══════════════════════════════════════════════════════════╣
echo ║  在浏览器中打开 http://localhost:%FRONTEND_PORT% 开始使用    ║
echo ║  按 Ctrl+C 或关闭此窗口停止所有服务                        ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

:: 保持窗口，等待用户关闭
echo 服务运行中... 按任意键停止所有服务并退出
pause >nul

:: 清理：停止由本脚本启动的进程
echo.
echo 正在停止服务...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%BACKEND_PORT% " ^| findstr "LISTENING"') do (
    taskkill /PID %%a /F >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%FRONTEND_PORT% " ^| findstr "LISTENING"') do (
    taskkill /PID %%a /F >nul 2>&1
)
echo 服务已停止
goto :eof

:error_exit
echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║                    启动失败                              ║
echo ║  请检查上述错误信息并修复后重试                           ║
echo ╚══════════════════════════════════════════════════════════╝
echo.
pause
exit /b 1
