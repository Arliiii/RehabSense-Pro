@echo off
setlocal EnableExtensions
title RehabSense Pro - WiFi firewall rule
cd /d "%~dp0"

rem Adds (or removes) the Windows Firewall rule for WiFi mode "ESP32 connects to PC".
rem Not needed for the recommended mode "PC connects to ESP32".
rem
rem Usage (right-click -> Run as administrator):
rem   wifi_firewall.bat            allow TCP port 5005 from the local network
rem   wifi_firewall.bat remove     delete the rule again
rem   wifi_firewall.bat 6000       allow another port

set "RULE=RehabSense Pro WiFi ESP32"
set "PORT=5005"
set "ACTION=add"
if /i "%~1"=="remove" set "ACTION=remove"
if not "%~1"=="" if /i not "%~1"=="remove" set "PORT=%~1"

echo ================================================================
echo   RehabSense Pro - Windows Firewall rule for WiFi mode
echo ================================================================
echo.

net session >nul 2>nul
if errorlevel 1 goto :not_admin

netsh advfirewall firewall delete rule name="%RULE%" >nul 2>nul
if /i "%ACTION%"=="remove" goto :removed

netsh advfirewall firewall add rule name="%RULE%" dir=in action=allow protocol=TCP localport=%PORT% remoteip=localsubnet profile=any
if errorlevel 1 goto :failed
echo.
echo   Rule added: inbound TCP port %PORT%, only from devices on the same local network.
echo   The ESP32 can now connect to this PC.
echo   Remove it later with:  wifi_firewall.bat remove   [as administrator]
goto :finish

:removed
echo   Rule "%RULE%" removed.
goto :finish

:not_admin
echo [ERROR] This needs administrator rights.
echo         Right-click wifi_firewall.bat and choose "Run as administrator".
goto :finish

:failed
echo [ERROR] netsh could not add the rule - send the output above to your mentor.

:finish
echo.
pause
exit /b 0
