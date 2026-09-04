@echo off
setlocal
cd /d "%~dp0"
title 4D Quant Research - Logs

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\logs-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Unable to show logs. Review the message above.
)

pause
exit /b %EXIT_CODE%
