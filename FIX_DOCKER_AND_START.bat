@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title 4D Quant Research - Fix Docker and Start
set "DOCKER_HOST="
set "DOCKER_CONTEXT="
set "PROJECT="

where git.exe >nul 2>&1
if errorlevel 1 (
  echo.
  echo ERROR: Git for Windows was not found.
  echo Install Git for Windows, then run this file again.
  pause
  exit /b 1
)

call :CHECK_PROJECT "%~dp0"
if defined PROJECT goto FOUND
call :CHECK_PROJECT "%USERPROFILE%\Desktop\lottery-4d-quant-v0.1.0\lottery-4d-quant"
if defined PROJECT goto FOUND
call :CHECK_PROJECT "%USERPROFILE%\Desktop\lottery-4d-quant"
if defined PROJECT goto FOUND

for /f "usebackq delims=" %%G in (`powershell.exe -NoLogo -NoProfile -Command "$ErrorActionPreference='SilentlyContinue'; Get-ChildItem -LiteralPath ([Environment]::GetFolderPath('Desktop')) -Directory -Recurse -Force | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName '.git') } | ForEach-Object { $r = git -C $_.FullName remote get-url origin 2^>$null; if ($r -match 'nbbk/lottery-4d-quant(?:\.git)?$') { $_.FullName; break } }"`) do (
  set "PROJECT=%%G"
)

:FOUND
if not defined PROJECT (
  echo.
  echo ERROR: The lottery-4d-quant Git folder could not be found on the Desktop.
  echo Open the project folder and run UPDATE_AND_START.bat once, or move this file into the project folder.
  pause
  exit /b 1
)

cd /d "%PROJECT%"
echo [4D] Project: %PROJECT%
echo [4D] Downloading the latest Docker repair tool...

git pull --ff-only origin main
if errorlevel 1 (
  echo.
  echo ERROR: git pull failed. Check the network or local file changes.
  echo Run: git status
  pause
  exit /b 1
)

if not exist "%PROJECT%\REPAIR_DOCKER.bat" (
  echo.
  echo ERROR: REPAIR_DOCKER.bat is still missing after the update.
  pause
  exit /b 1
)

call "%PROJECT%\REPAIR_DOCKER.bat"
exit /b %ERRORLEVEL%

:CHECK_PROJECT
set "CANDIDATE=%~1"
if not exist "!CANDIDATE!\.git" exit /b 0
if not exist "!CANDIDATE!\docker-compose.yml" exit /b 0
set "REMOTE="
for /f "delims=" %%R in ('git -C "!CANDIDATE!" remote get-url origin 2^>nul') do set "REMOTE=%%R"
echo !REMOTE! | findstr /i "nbbk/lottery-4d-quant" >nul
if not errorlevel 1 set "PROJECT=!CANDIDATE!"
exit /b 0
