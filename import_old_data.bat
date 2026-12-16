@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Run setup.bat first.
 pause
 exit /b 1
)
echo Stop the old server and the new server before copying.
echo Enter the OLD folder which contains run.py and instance.
".venv\Scripts\python.exe" import_old_data.py
pause
