@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title 4D Quant Research - Start
set "DOCKER_HOST="
set "DOCKER_CONTEXT="

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Startup failed. Review the message above.
  echo For Docker Desktop or WSL errors, double-click REPAIR_DOCKER.bat.
  pause
)

exit /b %EXIT_CODE%
