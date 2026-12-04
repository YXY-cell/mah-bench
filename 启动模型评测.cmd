@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python studio_server.py --open) else (py -3 studio_server.py --open)
if errorlevel 1 pause
