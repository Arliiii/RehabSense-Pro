@echo off
setlocal EnableExtensions
title RehabSense Pro - Server
cd /d "%~dp0"

rem Usage:  run_server.bat            normal start
rem         run_server.bat --reload   restart automatically when code changes (development)

set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :no_venv

set "RELOAD_FLAG="
if /i "%~1"=="--reload" set "RELOAD_FLAG=--reload"

"%VENV_PY%" tools\check_environment.py --port-only
if errorlevel 1 goto :port_busy

echo ================================================================
echo   RehabSense Pro server
echo.
echo   Dashboard : http://127.0.0.1:8000
echo   API docs  : http://127.0.0.1:8000/docs
echo.
echo   The browser opens automatically when the server is ready.
echo   Press Ctrl+C in this window to stop the server.
echo ================================================================
echo.

rem Open the browser in the background once /api/health answers.
start "" /b "%VENV_PY%" tools\open_browser.py

"%VENV_PY%" -m uvicorn rehabsense.main:app --host 127.0.0.1 --port 8000 %RELOAD_FLAG%
if errorlevel 1 goto :server_error
exit /b 0

:no_venv
echo [ERROR] Virtual environment not found. Double-click setup.bat first.
echo.
pause
exit /b 1

:port_busy
echo [ERROR] Port 8000 is already in use.
echo         RehabSense Pro is probably already running in another window.
echo         Close that window, or open http://127.0.0.1:8000 directly.
echo.
pause
exit /b 1

:server_error
echo.
echo [ERROR] The server stopped with an error - see the messages above.
echo.
pause
exit /b 1
