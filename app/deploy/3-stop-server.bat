@echo off
rem Spoken English for Madrasah - stop the background server (for example before moving the data folder).
rem Right-click and choose "Run as administrator".
schtasks /end /tn "English Lab Server"
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":443 " ^| findstr LISTENING') do taskkill /f /t /pid %%p >nul 2>&1
echo Stopped. To start again: restart the PC, or run 2-start-server.bat.
pause
