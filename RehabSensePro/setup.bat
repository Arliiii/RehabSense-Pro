@echo off
setlocal EnableExtensions
title RehabSense Pro - Setup
cd /d "%~dp0"

echo ================================================================
echo   RehabSense Pro - Windows setup (complete system v1.0)
echo   Folder: %CD%
echo ================================================================
echo.

rem ------------------------------------------------------------------
rem  1) Find Python 3.13 or 3.12 (64-bit)
rem     Preference: py launcher 3.13, py launcher 3.12, then "python".
rem ------------------------------------------------------------------
echo [1/5] Looking for Python 3.12 or 3.13 ...
set "PY_CMD="
set "VERSION_CHECK=import sys, struct; sys.exit(0 if sys.version_info[:2] in ((3, 12), (3, 13)) and struct.calcsize('P') == 8 else 1)"

where py >nul 2>nul
if errorlevel 1 goto :try_python
py -3.13 -c "%VERSION_CHECK%" >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3.13"
if defined PY_CMD goto :python_found
py -3.12 -c "%VERSION_CHECK%" >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3.12"
if defined PY_CMD goto :python_found

:try_python
python -c "%VERSION_CHECK%" >nul 2>nul
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto :python_found
goto :fail_python

:python_found
echo       Found a supported Python using: %PY_CMD%
%PY_CMD% --version
echo.

rem ------------------------------------------------------------------
rem  2) Create (or reuse) the virtual environment .venv
rem ------------------------------------------------------------------
set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :create_venv

"%VENV_PY%" -c "%VERSION_CHECK%" >nul 2>nul
if not errorlevel 1 goto :venv_ok
echo [2/5] Existing .venv is broken or uses another Python version. Recreating it ...
rmdir /s /q ".venv"
if exist ".venv" goto :fail_venv_delete

:create_venv
echo [2/5] Creating virtual environment .venv ...
%PY_CMD% -m venv .venv
if errorlevel 1 goto :fail_venv
if not exist "%VENV_PY%" goto :fail_venv
goto :venv_ready

:venv_ok
echo [2/5] Using existing virtual environment .venv

:venv_ready
echo.

rem ------------------------------------------------------------------
rem  3) Install dependencies
rem ------------------------------------------------------------------
echo [3/5] Upgrading pip ...
"%VENV_PY%" -m pip install --upgrade pip --disable-pip-version-check
if errorlevel 1 goto :fail_pip
echo.
echo [3/5] Installing dependencies from requirements-dev.txt ...
echo       This can take a few minutes the first time.
"%VENV_PY%" -m pip install -r requirements-dev.txt --disable-pip-version-check
if errorlevel 1 goto :fail_pip
echo.

rem ------------------------------------------------------------------
rem  4) Check the installation
rem ------------------------------------------------------------------
echo [4/5] Checking the environment ...
"%VENV_PY%" tools\check_environment.py
if errorlevel 1 goto :fail_check
echo.

rem ------------------------------------------------------------------
rem  5) Run the automated tests
rem ------------------------------------------------------------------
echo [5/5] Running automated tests ...
"%VENV_PY%" -m pytest -q -p no:cacheprovider
if errorlevel 1 goto :fail_tests
echo.

echo ================================================================
echo   SETUP COMPLETED SUCCESSFULLY
echo.
echo   Next step: double-click run_server.bat
echo   Dashboard: http://127.0.0.1:8000
echo ================================================================
echo.
pause
exit /b 0

rem ------------------------------------------------------------------
rem  Error handlers
rem ------------------------------------------------------------------
:fail_python
echo.
echo [ERROR] Python 3.12 or 3.13 [64-bit] was not found.
echo         1. Download Python 3.13 or 3.12 "Windows installer [64-bit]" from
echo            https://www.python.org/downloads/windows/
echo         2. In the installer, tick "Add python.exe to PATH".
echo         3. Close this window and run setup.bat again.
goto :end_with_error

:fail_venv
echo.
echo [ERROR] Could not create the virtual environment .venv
echo         Make sure the folder is not read-only and try again.
goto :end_with_error

:fail_venv_delete
echo.
echo [ERROR] Could not delete the old .venv folder.
echo         Close VS Code terminals and servers that use it, then run setup.bat again.
goto :end_with_error

:fail_pip
echo.
echo [ERROR] Installing packages failed. Check the internet connection and
echo         send the messages above to your mentor.
goto :end_with_error

:fail_check
echo.
echo [ERROR] The environment check found problems - see the [FAIL] lines above.
goto :end_with_error

:fail_tests
echo.
echo [ERROR] Some automated tests failed - send the output above to your mentor.
goto :end_with_error

:end_with_error
echo.
pause
exit /b 1
