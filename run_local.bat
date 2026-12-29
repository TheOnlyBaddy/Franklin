@echo off
cd /d "%~dp0"
rem Windows Terminal shows the emojis. "here" means this window is already the right one.
if defined WT_SESSION goto run
if "%~1"=="here" goto run
where wt.exe >nul 2>nul || goto run
start "" wt.exe -d "%~dp0." cmd /c .\run_local.bat here && exit /b
:run
venv\Scripts\python.exe run_local.py
if not "%errorlevel%"=="0" pause
