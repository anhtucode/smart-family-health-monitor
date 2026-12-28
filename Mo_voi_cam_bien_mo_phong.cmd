@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0scripts\windows.ps1" -Simulator
if errorlevel 1 pause
