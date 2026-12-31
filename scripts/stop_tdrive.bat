@echo off
cd /d "%~dp0.."
title T-Drive - Stop
.venv\Scripts\python.exe -m tdrive.launcher stop
if errorlevel 1 pause
