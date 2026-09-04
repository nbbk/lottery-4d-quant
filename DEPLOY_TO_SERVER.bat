@echo off
setlocal
cd /d "%~dp0"
title 4D Quant Research - Deploy to Server

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\deploy-server-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Remote deployment failed. Review the message above.
  pause
)

exit /b %EXIT_CODE%
