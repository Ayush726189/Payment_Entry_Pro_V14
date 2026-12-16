@echo off
setlocal
cd /d "%~dp0"
title Payment Entry Pro - Local Server
if not exist ".venv\Scripts\python.exe" (
 echo Run setup.bat first.
 pause
 exit /b 1
)
set "PAYMENT_LAN=0"
set "OPEN_BROWSER=1"
echo Keep this window open while using Payment Entry Pro.
echo Open http://127.0.0.1:5000/
echo Admin sign-in: http://127.0.0.1:5000/admin/login
".venv\Scripts\python.exe" run.py
pause
