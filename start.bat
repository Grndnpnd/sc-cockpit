@echo off
rem Starts the bridge. "start.bat --mock" shows made-up data instead of the game.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.ps1 first: see README.md
  pause
  exit /b 1
)
.venv\Scripts\python.exe bridge\bridge.py %*
if errorlevel 1 pause
