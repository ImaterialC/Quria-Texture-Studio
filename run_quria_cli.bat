@echo off
setlocal EnableExtensions

set "REPO_ROOT=%~dp0"
if "%REPO_ROOT:~-1%"=="\" set "REPO_ROOT=%REPO_ROOT:~0,-1%"
set "PYTHONPATH=%REPO_ROOT%\src;%PYTHONPATH%"

where py >nul 2>&1
if %ERRORLEVEL%==0 (
    py -3 -m quria %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
    python -m quria %*
    exit /b %ERRORLEVEL%
)

echo [ERROR] Python 3.10+ was not found in PATH.
exit /b 1
