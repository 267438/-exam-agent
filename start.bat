@echo off
rem ==============================================================
rem  exam-agent һ��������Windows��
rem    ��� FastAPI / uvicorn   ->  http://127.0.0.1:8000
rem    ǰ�� Next.js / Turbopack ->  http://localhost:3000
rem
rem  �÷���˫�����ļ����ɣ�Ҳ�����ն�ִ�� start.bat
rem       �� EXAM_AGENT_NO_BROWSER=1 �ɽ�ֹ�Զ��������
rem
rem  ���ű��������� CHANGELOG �м�¼���ļ����ӣ�
rem   * ��˶˿ڹ̶� 8000���� frontend/.env.local �� BACKEND_URL ͬ�ھ���
rem     �ھ���һ�»��õ�¼�� 502 / ECONNREFUSED��CHG-012����
rem   * ǰ�˲��� npm/npx��ֱ�ӵ��ñ��� next �����ƣ�
rem     ���� npm shim ���Ӵ���������� wsl.exe��
rem   * ����·���� %~dp0 �Ƶ�����д������·������Ŀ¼/�����������ã�CHG-014����
rem   * ̽�Ȿ������һ�ɼ� --noproxy "*"������ᱻ http_proxy ���� 502��CHG-012����
rem   * �������ǰ�� backend Ŀ¼ִ�� sync_schema���ݵȲ���ȱʧ�С�
rem     create_all() ���ľɱ�ȱ��ʱ����������ӻ�ֱ���˳���
rem
rem  !!! ���ļ������� GBK(cp936) ���� + CRLF ���� !!!
rem      ���룺���� Windows ����̨Ĭ�� 936��GBK ��ֱ��������ʾ��
rem            ��� UTF-8 �����룻���ڽű����� chcp 65001 ���� cmd ��
rem            �������������λ����ʵ�⣬����Ϊ�����������ڲ����ⲿ�������
rem      ���У������� CRLF���� LF ͬ������ cmd ��������λ���ű�ֱ��ը������ʵ�⣩��
rem      �ñ༭��/���߸��걾�ļ�����ȷ��������û���Ļ�ȥ��
rem ==============================================================

setlocal EnableExtensions EnableDelayedExpansion

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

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
echo   exam-agent һ������
echo ==============================================================
echo   �ֿ��Ŀ¼ : %ROOT%
echo   ���       : %BACKEND_URL%   (FastAPI / uvicorn)
echo   ǰ��       : %FRONTEND_URL%  (Next.js / Turbopack)
echo ==============================================================
echo.

rem --------------------------------------------------------------
rem  [1/3] �����Լ�
rem --------------------------------------------------------------
echo [1/3] �����Լ�
echo --------------------------------------------------------------

call :check_cmd "python" "Python"
call :check_cmd "node" "Node.js"

if not exist "%ROOT%\backend\.env" (
    echo   [X] ȱ�� backend\.env  -- �����뺬 AUTH_SECRET_KEY�������˾ܾ�����
    set /a FAIL+=1
) else (
    echo   [OK] backend\.env ����
)

if not exist "%ROOT%\frontend\.env.local" (
    echo   [X] ȱ�� frontend\.env.local
    set /a FAIL+=1
) else (
    echo   [OK] frontend\.env.local ����
)

rem AUTH_SECRET_KEY������������ǿ���ȡֵһ��
set "K_BE="
for /f "usebackq tokens=1,* delims==" %%A in (`findstr /R /C:"^AUTH_SECRET_KEY=." "%ROOT%\backend\.env" 2^>nul`) do set "K_BE=%%B"
set "K_FE="
for /f "usebackq tokens=1,* delims==" %%A in (`findstr /R /C:"^AUTH_SECRET_KEY=." "%ROOT%\frontend\.env.local" 2^>nul`) do set "K_FE=%%B"

if not defined K_BE (
    echo   [X] backend\.env ��û�зǿյ� AUTH_SECRET_KEY  -- ��˻�ܾ�����
    set /a FAIL+=1
) else if not defined K_FE (
    echo   [X] frontend\.env.local ��û�зǿյ� AUTH_SECRET_KEY
    set /a FAIL+=1
) else (
    if "!K_BE!"=="!K_FE!" (
        echo   [OK] ǰ��� AUTH_SECRET_KEY һ��
    ) else (
        echo   [X] ǰ��� AUTH_SECRET_KEY ��һ��  -- �����Ϊ����¼�ɹ�����δ��¼��
        set /a FAIL+=1
    )
)

if not exist "%ROOT%\frontend\node_modules\next\dist\bin\next" (
    echo   [X] ȱ�� frontend\node_modules  -- ������ frontend\ �°�װ����
    set /a FAIL+=1
) else (
    echo   [OK] ǰ�������Ѱ�װ
)

python -c "import fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo   [X] ��� Python ����������  -- ��ִ��: pip install -r backend\requirements.txt
    set /a FAIL+=1
) else (
    echo   [OK] ��� Python �������� ^(fastapi / uvicorn^)
    call :sync_schema
)

if "%HAVE_CURL%"=="0" (
    echo   [!] δ�ҵ� curl.exe�������������������̽�⣬��ֱ�ӿ����񴰿���־
)

rem --------------------------------------------------------------
rem  [2/3] �˿ڼ��
rem --------------------------------------------------------------
echo.
echo [2/3] �˿ڼ��
echo --------------------------------------------------------------

call :check_port %BACKEND_PORT% "���"
call :check_port %FRONTEND_PORT% "ǰ��"

if !FAIL! GTR 0 (
    echo.
    echo ==============================================================
    echo   �Լ�δͨ������ !FAIL! �����⣬����ֹ������
    echo ==============================================================
    echo.
    pause
    exit /b 1
)

rem --------------------------------------------------------------
rem  [3/3] ��������
rem --------------------------------------------------------------
echo.
echo [3/3] ����ǰ��ˣ����Ե���־���ڼ���������
echo --------------------------------------------------------------

start "%TITLE_BACKEND%" /D "%ROOT%\backend" cmd /k "python -m uvicorn app.main:app --reload --host 127.0.0.1 --port %BACKEND_PORT%"
start "%TITLE_FRONTEND%" /D "%ROOT%\frontend" cmd /k "node ./node_modules/next/dist/bin/next dev -p %FRONTEND_PORT%"
echo   [OK] ��������˴��� ^(%TITLE_BACKEND%^)
echo   [OK] ������ǰ�˴��� ^(%TITLE_FRONTEND%^)

echo.
echo   �ȴ�������� ...
call :wait_http "%BACKEND_URL%/openapi.json" 60 "���"
set "OK_BE=!ERRORLEVEL!"
call :wait_http "%FRONTEND_URL%/login" 90 "ǰ��"
set "OK_FE=!ERRORLEVEL!"

echo.
echo ==============================================================
if "!OK_BE!"=="0" (echo   [OK] ��˾���   %BACKEND_URL%) else (echo   [X] ���δ����   �뿴��˴��ڵı���)
if "!OK_FE!"=="0" (echo   [OK] ǰ�˾���   %FRONTEND_URL%) else (echo   [X] ǰ��δ����   �뿴ǰ�˴��ڵı���)
echo ==============================================================
echo   ��������� : %FRONTEND_URL%
echo   ע��       : ���� localhost����Ҫ�þ����� IP
echo                Next.js 16 �����ط� localhost �Ŀ�����Դ��ҳ��Ῠ�ڡ������С�
echo   ֹͣ����   : �ر���������־���ڣ����ڴ����ڰ� Ctrl+C
echo ==============================================================
echo.

if "!OK_FE!"=="0" (
    if not defined EXAM_AGENT_NO_BROWSER start "" "%FRONTEND_URL%"
)

pause
exit /b 0

rem ==============================================================
rem  �ӹ���
rem ==============================================================

rem --- �ݵȲ��� SQLite ȱʧ�У�ʧ������� FAIL ---
:sync_schema
pushd "%ROOT%\backend"
python -m scripts.sync_schema
if errorlevel 1 (
    echo   [X] ���ݿ��ж���ʧ�� -- ��˻���ȱ���޷��������
    set /a FAIL+=1
    popd
    exit /b 1
)
popd
echo   [OK] ���ݿ����Ѷ���
exit /b 0

rem --- ��������Ƿ���ڣ�����ӡ�汾 ---
:check_cmd
set "CMDEXE=%~1"
set "CMDLABEL=%~2"
set "CMDVER="
for /f "delims=" %%V in ('!CMDEXE! --version 2^>^&1') do if not defined CMDVER set "CMDVER=%%V"
if not defined CMDVER (
    echo   [X] δ�ҵ� !CMDLABEL! ^(!CMDEXE!^)  -- �밲װ������ PATH
    set /a FAIL+=1
) else (
    echo   [OK] !CMDLABEL! : !CMDVER!
)
exit /b 0

rem --- ���˿��Ƿ���У�ռ��������������� ---
:check_port
set "CPORT=%~1"
set "CPNAME=%~2"
set "CPID="
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /R /C:":!CPORT! .*LISTENING"') do set "CPID=%%P"
if defined CPID (
    echo   [X] �˿� !CPORT! ^(!CPNAME!^) �ѱ� PID !CPID! ռ��
    echo       ���Ƚ�����������:  taskkill /F /T /PID !CPID!
    set /a FAIL+=1
) else (
    echo   [OK] �˿� !CPORT! ^(!CPNAME!^) ����
)
exit /b 0

rem --- ��ѯ URL ֱ���������� HTTP ״̬�룻%1=url %2=��ʱ�� %3=��ʾ�� ---
:wait_http
setlocal EnableDelayedExpansion
set "WURL=%~1"
set "WTIMEOUT=%~2"
set "WNAME=%~3"
set /a WELAPSED=0

if "%HAVE_CURL%"=="0" (
    echo   [!] !WNAME! ����̽����������û�� curl.exe��
    endlocal & exit /b 0
)

:wait_http_loop
call :probe_http "!WURL!"
if not "!HTTP_CODE!"=="000" (
    echo   [OK] !WNAME! �Ѿ��� ^(HTTP !HTTP_CODE!^)
    endlocal & exit /b 0
)
set /a WELAPSED+=2
if !WELAPSED! GEQ !WTIMEOUT! (
    echo   [X] !WNAME! �� !WTIMEOUT! ����δ����
    endlocal & exit /b 1
)
ping -n 3 127.0.0.1 >nul 2>nul
goto :wait_http_loop

rem --- ̽�� URL�����д�� HTTP_CODE��000 ��ʾ�����ϣ� ---
:probe_http
set "HTTP_CODE=000"
if "%HAVE_CURL%"=="0" exit /b 0
for /f "delims=" %%C in ('curl.exe -s -o nul --noproxy "*" --max-time 3 -w "%%{http_code}" "%~1" 2^>nul') do set "HTTP_CODE=%%C"
exit /b 0
