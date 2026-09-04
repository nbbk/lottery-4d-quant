@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title 4D Quant Research - Repair Docker Desktop
set "DOCKER_HOST="
set "DOCKER_CONTEXT="

if not exist "%~dp0scripts\repair-docker-windows.ps1" (
  echo.
  echo ERROR: scripts\repair-docker-windows.ps1 was not found.
  echo Run git pull --ff-only origin main first, then retry.
  pause
  exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\repair-docker-windows.ps1"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
  echo.
  echo Repair did not complete. Open diagnostics\docker-repair-latest.txt.
  pause
)

exit /b %EXIT_CODE%
