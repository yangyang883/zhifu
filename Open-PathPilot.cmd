@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0scripts\start-native.ps1" -Action Open
if errorlevel 1 pause
