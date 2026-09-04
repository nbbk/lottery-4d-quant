@echo off
setlocal
cd /d "%~dp0"
title 4D Quant Research - Update and Start

where git >nul 2>&1
if errorlevel 1 (
  echo.
  echo ERROR: Git for Windows was not found.
  echo Install Git first, or use START.bat without automatic updates.
  pause
  exit /b 1
)

if not exist ".git" (
  echo.
  echo ERROR: This folder is not a Git working copy.
  echo Use START.bat instead.
  pause
  exit /b 1
)

set "DIRTY="
for /f "delims=" %%I in ('git status --porcelain 2^>nul') do set "DIRTY=1"
if defined DIRTY (
  echo.
  echo ERROR: Local file changes were detected.
  echo Commit or discard them before automatic update.
  pause
  exit /b 1
)

echo [4D] Downloading the latest launcher and application updates...
git pull --ff-only origin main
if errorlevel 1 (
  echo.
  echo ERROR: git pull failed. The existing installation was left unchanged.
  pause
  exit /b 1
)

call "%~dp0START.bat"
exit /b %ERRORLEVEL%
