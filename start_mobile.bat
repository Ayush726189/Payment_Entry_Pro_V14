@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
 echo Run setup.bat first.
 pause
 exit /b 1
)
echo Trusted private Wi-Fi only. Do not expose port 5000 to the internet.
echo Use the PC IPv4 address shown below on your phone: http://PC-IP:5000
ipconfig
set PAYMENT_LAN=1
.venv\Scripts\python.exe run.py
pause
