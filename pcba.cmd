@echo off
rem One command for everything on Windows:   pcba doctor ^| new ^| check ^| build ^| ...      (.\pcba in PowerShell)
rem It runs in the environment that "pcba setup" made here (.venv, on your own KiCad 10). Without one it runs in a Docker
rem image that has KiCad and every tool; the first run builds that image. See pcba for the same thing in sh.
setlocal
set "ROOT=%~dp0"
if /i "%~1"=="setup" goto setup
if defined PCBA_DOCKER goto docker
if not exist "%ROOT%.venv\Scripts\python.exe" goto docker
"%ROOT%.venv\Scripts\python.exe" -m pcb_automation %*
rem the exit code by name, and not inside brackets: a bare "exit /b" can turn a failed check into 0
exit /b %ERRORLEVEL%
:docker
where docker >nul 2>nul
if errorlevel 1 (
    echo pcba is not set up yet. Either:
    echo   install KiCad 10 ^(https://www.kicad.org/download/^) and run   pcba setup
    echo   or install Docker Desktop and run this command again, in this folder
    exit /b 2
)
docker info >nul 2>nul
if errorlevel 1 (
    echo Docker is installed, but it does not answer: start Docker Desktop and run this command again.
    echo Or install KiCad 10 ^(https://www.kicad.org/download/^) and run   pcba setup
    exit /b 2
)
docker info --format "{{.OSType}}" | findstr /i linux >nul
if errorlevel 1 (
    echo Docker runs Windows containers here: switch Docker Desktop to Linux containers and run this command again.
    echo Or install KiCad 10 ^(https://www.kicad.org/download/^) and run   pcba setup
    exit /b 2
)
set "IMAGE=pcb-automation:windows"
docker build --quiet --platform linux/amd64 -t %IMAGE% "%ROOT%." >nul
if errorlevel 1 (
    echo The Docker image could not be built:   docker build "%ROOT%."   shows why.
    exit /b 2
)
rem the checkout is /work in the image: board scripts have to be inside it, and paths use / 
docker run --rm -i --init --platform linux/amd64 -v "%ROOT%.:/work" -w /work -e PYTHONPATH=/work/src -e PYTHONDONTWRITEBYTECODE=1 %IMAGE% %*
exit /b %ERRORLEVEL%

:setup
set "ARGS="
shift
:more
if "%~1"=="" goto start
set ARGS=%ARGS% "%~1"
shift
goto more
:start
set "PYTHON="
for %%P in ("%KICAD_BIN%\python.exe" "%ProgramFiles%\KiCad\10.0\bin\python.exe" "%LOCALAPPDATA%\Programs\KiCad\10.0\bin\python.exe") do (
    if not defined PYTHON if exist %%P set "PYTHON=%%~P"
)
if not defined PYTHON (
    echo KiCad 10 was not found. Install it from https://www.kicad.org/download/, or set KICAD_BIN to its bin folder.
    exit /b 2
)
"%PYTHON%" "%ROOT%scripts\setup.py"%ARGS%
exit /b %ERRORLEVEL%
