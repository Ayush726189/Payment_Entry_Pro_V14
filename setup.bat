@echo off
setlocal
cd /d "%~dp0"
title Payment Entry Pro - Setup
echo Preparing your private Python environment...
if exist ".venv\Scripts\python.exe" goto install
for %%V in (3.12 3.13 3.11 3.14) do (
 py -%%V -c "import sys" >nul 2>&1
 if not errorlevel 1 (
  py -%%V -m venv .venv
  if not errorlevel 1 goto install
 )
)
python -c "import sys;sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,14) else 1)" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .venv
if errorlevel 1 goto fail
:install
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
echo.
echo Setup complete.
echo If you are upgrading, run import_old_data.bat BEFORE the first start.
echo Otherwise, run start.bat to open Payment Entry Pro.
pause
exit /b 0
:missing
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo Enable Add Python to PATH and run setup.bat again.
pause
exit /b 1
:fail
echo Setup could not finish. Check the message above and your connection.
pause
exit /b 1
