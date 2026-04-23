@echo off
REM EDS Agent Studio V2 Launcher (Windows)
REM 이 파일을 EDS_Agent_Studio_V2 폴더의 부모 폴더에 두고 더블클릭하거나,
REM 폴더 안에 두고 python main.py 대신 실행하세요.

setlocal

REM 이 배치 파일이 있는 디렉토리
set "HERE=%~dp0"

REM Python 실행 (가상환경이 있으면 우선 사용)
if exist "%HERE%venv\Scripts\python.exe" (
    set "PY=%HERE%venv\Scripts\python.exe"
) else (
    set "PY=python"
)

REM 프록시 제거 (로컬 Ollama 접속용)
set HTTP_PROXY=
set HTTPS_PROXY=
set http_proxy=
set https_proxy=
set NO_PROXY=localhost,127.0.0.1,::1

REM 실행
cd /d "%HERE%"
"%PY%" -m eds_agent_studio_v2.main
if errorlevel 1 (
    echo.
    echo ❌ 실행 실패. Enter 키를 눌러 창을 닫으세요.
    pause >nul
)

endlocal
