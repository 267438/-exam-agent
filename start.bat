@echo off
rem ==============================================================
rem  exam-agent 一键启动（Windows）
rem    后端 FastAPI / uvicorn   ->  http://127.0.0.1:8000
rem    前端 Next.js / Turbopack ->  http://localhost:3000
rem
rem  用法：双击本文件即可；也可在终端执行 start.bat
rem       设 EXAM_AGENT_NO_BROWSER=1 可禁止自动打开浏览器
rem
rem  本脚本刻意规避了 CHANGELOG 中记录过的几个坑：
rem   * 后端端口固定 8000，与 frontend/.env.local 的 BACKEND_URL 同口径；
rem     口径不一致会让登录报 502 / ECONNREFUSED（CHG-012）。
rem   * 前端不走 npm/npx，直接调用本地 next 二进制；
rem     本机 npm shim 会间接触发被封禁的 wsl.exe。
rem   * 所有路径由 %~dp0 推导，不写死绝对路径，换目录/换机器都能用（CHG-014）。
rem   * 探测本机服务一律加 --noproxy "*"，否则会被 http_proxy 拦成 502（CHG-012）。
rem   * 启动服务前在 backend 目录执行 sync_schema，幂等补齐缺失列。
rem     create_all() 不补旧表缺列，否则启动钩子会直接退出。
rem
rem  !!! 本文件必须是 GBK(cp936) 编码 + CRLF 换行 !!!
rem      编码：中文 Windows 控制台默认 936，GBK 可直接正常显示。
rem            存成 UTF-8 会乱码；而在脚本里用 chcp 65001 会让 cmd 的
rem            批处理解析器错位（已实测，表现为大量「不是内部或外部命令」）。
rem      换行：必须是 CRLF。纯 LF 同样会让 cmd 解析器错位、脚本直接炸掉（已实测）。
rem      用编辑器/工具改完本文件后，请确认这两点没被改回去。
rem ==============================================================

setlocal EnableExtensions EnableDelayedExpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

set "PYTHON_EXE=python"
if exist "%ROOT%\.venv\Scripts\python.exe" set "PYTHON_EXE=%ROOT%\.venv\Scripts\python.exe"

set "BACKEND_PORT=8000"
set "FRONTEND_PORT=3000"
set "BACKEND_URL=http://127.0.0.1:%BACKEND_PORT%"
set "FRONTEND_URL=http://localhost:%FRONTEND_PORT%"
set "TITLE_BACKEND=exam-agent backend %BACKEND_PORT%"
set "TITLE_FRONTEND=exam-agent frontend %FRONTEND_PORT%"

set "HAVE_CURL=0"
where curl.exe >nul 2>nul && set "HAVE_CURL=1"
set /a FAIL=0

title exam-agent launcher
echo ==============================================================
echo   exam-agent 一键启动
echo ==============================================================
echo   仓库根目录 : %ROOT%
echo   后端       : %BACKEND_URL%   (FastAPI / uvicorn)
echo   前端       : %FRONTEND_URL%  (Next.js / Turbopack)
echo ==============================================================
echo.

rem --------------------------------------------------------------
rem  [1/3] 环境自检
rem --------------------------------------------------------------
echo [1/3] 环境自检
echo --------------------------------------------------------------

call :check_cmd "%PYTHON_EXE%" "Python"
call :check_cmd "node" "Node.js"

if not exist "%ROOT%\backend\.env" (
    echo   [X] 缺少 backend\.env  -- 它必须含 AUTH_SECRET_KEY，否则后端拒绝启动
    set /a FAIL+=1
) else (
    echo   [OK] backend\.env 存在
)

if not exist "%ROOT%\frontend\.env.local" (
    echo   [X] 缺少 frontend\.env.local
    set /a FAIL+=1
) else (
    echo   [OK] frontend\.env.local 存在
)

rem AUTH_SECRET_KEY：两处都必须非空且取值一致
set "K_BE="
for /f "usebackq tokens=1,* delims==" %%A in (`findstr /R /C:"^AUTH_SECRET_KEY=." "%ROOT%\backend\.env" 2^>nul`) do set "K_BE=%%B"
set "K_FE="
for /f "usebackq tokens=1,* delims==" %%A in (`findstr /R /C:"^AUTH_SECRET_KEY=." "%ROOT%\frontend\.env.local" 2^>nul`) do set "K_FE=%%B"

if not defined K_BE (
    echo   [X] backend\.env 里没有非空的 AUTH_SECRET_KEY  -- 后端会拒绝启动
    set /a FAIL+=1
) else if not defined K_FE (
    echo   [X] frontend\.env.local 里没有非空的 AUTH_SECRET_KEY
    set /a FAIL+=1
) else (
    if "!K_BE!"=="!K_FE!" (
        echo   [OK] 前后端 AUTH_SECRET_KEY 一致
    ) else (
        echo   [X] 前后端 AUTH_SECRET_KEY 不一致  -- 会表现为「登录成功但仍未登录」
        set /a FAIL+=1
    )
)

if not exist "%ROOT%\frontend\node_modules\next\dist\bin\next" (
    echo   [X] 缺少 frontend\node_modules  -- 请先在 frontend\ 下安装依赖
    set /a FAIL+=1
) else (
    echo   [OK] 前端依赖已安装
)

"%PYTHON_EXE%" -c "import fastapi, uvicorn, psycopg, alembic" >nul 2>nul
if errorlevel 1 (
    echo   [X] 后端 Python 依赖不完整  -- 请执行: pip install -r backend\requirements.txt
    set /a FAIL+=1
) else (
    echo   [OK] 后端 Python 依赖齐全 ^(fastapi / uvicorn^)
    call :sync_schema
)

if "%HAVE_CURL%"=="0" (
    echo   [!] 未找到 curl.exe，将跳过「服务就绪」探测，请直接看服务窗口日志
)

rem --------------------------------------------------------------
rem  [2/3] 端口检查
rem --------------------------------------------------------------
echo.
echo [2/3] 端口检查
echo --------------------------------------------------------------

call :check_port %BACKEND_PORT% "后端"
call :check_port %FRONTEND_PORT% "前端"

if !FAIL! GTR 0 (
    echo.
    echo ==============================================================
    echo   自检未通过：共 !FAIL! 项问题，已中止启动。
    echo ==============================================================
    echo.
    pause
    exit /b 1
)

rem --------------------------------------------------------------
rem  [3/3] 启动服务
rem --------------------------------------------------------------
echo.
echo [3/3] 启动前后端（各自的日志窗口即将弹出）
echo --------------------------------------------------------------

start "%TITLE_BACKEND%" /D "%ROOT%\backend" cmd /k ""%PYTHON_EXE%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port %BACKEND_PORT%"
start "%TITLE_FRONTEND%" /D "%ROOT%\frontend" cmd /k "node ./node_modules/next/dist/bin/next dev -p %FRONTEND_PORT%"
echo   [OK] 已启动后端窗口 ^(%TITLE_BACKEND%^)
echo   [OK] 已启动前端窗口 ^(%TITLE_FRONTEND%^)

echo.
echo   等待服务就绪 ...
call :wait_http "%BACKEND_URL%/openapi.json" 60 "后端"
set "OK_BE=!ERRORLEVEL!"
call :wait_http "%FRONTEND_URL%/login" 90 "前端"
set "OK_FE=!ERRORLEVEL!"

echo.
echo ==============================================================
if "!OK_BE!"=="0" (echo   [OK] 后端就绪   %BACKEND_URL%) else (echo   [X] 后端未就绪   请看后端窗口的报错)
if "!OK_FE!"=="0" (echo   [OK] 前端就绪   %FRONTEND_URL%) else (echo   [X] 前端未就绪   请看前端窗口的报错)
echo ==============================================================
echo   浏览器访问 : %FRONTEND_URL%
echo   注意       : 请用 localhost，不要用局域网 IP
echo                Next.js 16 会拦截非 localhost 的开发资源，页面会卡在「加载中」
echo   停止服务   : 关闭那两个日志窗口，或在窗口内按 Ctrl+C
echo ==============================================================
echo.

if "!OK_FE!"=="0" (
    if not defined EXAM_AGENT_NO_BROWSER start "" "%FRONTEND_URL%"
)

pause
exit /b 0

rem ==============================================================
rem  子过程
rem ==============================================================

rem --- 幂等补齐 SQLite 缺失列，失败计入 FAIL ---
:sync_schema
pushd "%ROOT%\backend"
"%PYTHON_EXE%" -m scripts.check_database
if errorlevel 1 (
    echo   [X] 数据库列对齐失败 -- 后端会因缺列无法正常启动
    set /a FAIL+=1
    popd
    exit /b 1
)
popd
echo   [OK] 数据库列已对齐
exit /b 0

rem --- 检查命令是否存在，并打印版本 ---
:check_cmd
set "CMDEXE=%~1"
set "CMDLABEL=%~2"
set "CMDVER="
for /f "delims=" %%V in ('"!CMDEXE!" --version 2^>^&1') do if not defined CMDVER set "CMDVER=%%V"
if not defined CMDVER (
    echo   [X] 未找到 !CMDLABEL! ^(!CMDEXE!^)  -- 请安装并加入 PATH
    set /a FAIL+=1
) else (
    echo   [OK] !CMDLABEL! : !CMDVER!
)
exit /b 0

rem --- 检查端口是否空闲；占用则给出结束命令 ---
:check_port
set "CPORT=%~1"
set "CPNAME=%~2"
set "CPID="
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /R /C:":!CPORT! .*LISTENING"') do set "CPID=%%P"
if defined CPID (
    echo   [X] 端口 !CPORT! ^(!CPNAME!^) 已被 PID !CPID! 占用
    echo       请先结束它再重试:  taskkill /F /T /PID !CPID!
    set /a FAIL+=1
) else (
    echo   [OK] 端口 !CPORT! ^(!CPNAME!^) 空闲
)
exit /b 0

rem --- 轮询 URL 直到返回任意 HTTP 状态码；%1=url %2=超时秒 %3=显示名 ---
:wait_http
setlocal EnableDelayedExpansion
set "WURL=%~1"
set "WTIMEOUT=%~2"
set "WNAME=%~3"
set /a WELAPSED=0

if "%HAVE_CURL%"=="0" (
    echo   [!] !WNAME! 就绪探测已跳过（没有 curl.exe）
    endlocal & exit /b 0
)

:wait_http_loop
call :probe_http "!WURL!"
if not "!HTTP_CODE!"=="000" (
    echo   [OK] !WNAME! 已就绪 ^(HTTP !HTTP_CODE!^)
    endlocal & exit /b 0
)
set /a WELAPSED+=2
if !WELAPSED! GEQ !WTIMEOUT! (
    echo   [X] !WNAME! 在 !WTIMEOUT! 秒内未就绪
    endlocal & exit /b 1
)
ping -n 3 127.0.0.1 >nul 2>nul
goto :wait_http_loop

rem --- 探测 URL，结果写入 HTTP_CODE（000 表示连不上） ---
:probe_http
set "HTTP_CODE=000"
if "%HAVE_CURL%"=="0" exit /b 0
for /f "delims=" %%C in ('curl.exe -s -o nul --noproxy "*" --max-time 3 -w "%%{http_code}" "%~1" 2^>nul') do set "HTTP_CODE=%%C"
exit /b 0
