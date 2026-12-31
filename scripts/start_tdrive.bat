@echo off
cd /d "%~dp0.."
title T-Drive - Start
if not exist .venv\Scripts\python.exe (
  echo T-Drive is not installed. Run: python scripts\install.py
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m tdrive.launcher start
if errorlevel 1 (
  echo.
  echo Could not start T-Drive. If this was first-time setup, run this again after signing in.
  echo Log: %LOCALAPPDATA%\T-Drive\T-Drive\mount.log
  pause
)
