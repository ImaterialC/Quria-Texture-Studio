@echo off
setlocal EnableExtensions

set "REPO_ROOT=%~dp0"
if "%REPO_ROOT:~-1%"=="\" set "REPO_ROOT=%REPO_ROOT:~0,-1%"
set "PYTHONPATH=%REPO_ROOT%\src;%PYTHONPATH%"

where py >nul 2>&1
if %ERRORLEVEL%==0 (
    py -3.15 -c "import PySide6" >nul 2>&1
    if %ERRORLEVEL%==0 (
        py -3.15 -m quria gui %*
        exit /b %ERRORLEVEL%
    )
    py -3 -m quria gui %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
    python -m quria gui %*
    exit /b %ERRORLEVEL%
)

echo [ERROR] Python 3.10+ with PySide6 was not found in PATH.
echo Install dependencies with: pip install -r requirements-gui.txt
exit /b 1
