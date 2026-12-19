@echo off
setlocal EnableExtensions
title RehabSense Pro - Tests
cd /d "%~dp0"

rem Usage:  run_tests.bat              run all tests, wait for a key at the end
rem         run_tests.bat --no-pause   do not wait at the end (for use inside a terminal)

set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :no_venv

echo ================================================================
echo   RehabSense Pro - automated tests
echo ================================================================
echo.
"%VENV_PY%" -m pytest -v -p no:cacheprovider
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" goto :passed

echo ================================================================
echo   SOME TESTS FAILED - send the complete output above to your mentor.
echo ================================================================
goto :finish

:passed
echo ================================================================
echo   ALL TESTS PASSED
echo ================================================================

:finish
if /i not "%~1"=="--no-pause" pause
exit /b %RESULT%

:no_venv
echo [ERROR] Virtual environment not found. Double-click setup.bat first.
if /i not "%~1"=="--no-pause" pause
exit /b 1
