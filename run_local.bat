@echo off
rem Double-click to test Franklin and the website on this PC.
cd /d "%~dp0"
venv\Scripts\python.exe run_local.py
if not "%errorlevel%"=="0" pause
