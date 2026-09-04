@echo off
setlocal
cd /d "%~dp0"
title 4D Quant Research - Update and Start

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-windows.ps1" -Update
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Update or startup failed. Review the message above.
  pause
)

exit /b %EXIT_CODE%
