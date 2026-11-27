@echo off
rem Spoken English for Madrasah - one-time setup on the SERVER PC.
rem Right-click this file and choose "Run as administrator".
rem Needs the internet ONCE (to install Python and its libraries). After that, never.
setlocal
pushd "%~dp0.."
rem Python and its libraries live inside the app folder, so every Windows account can run it.
set "UV_PYTHON_INSTALL_DIR=%CD%\python"
set "UV_CACHE_DIR=%CD%\uv-cache"
net session >nul 2>&1
if errorlevel 1 (
  echo.
  echo Please right-click 1-install-server.bat and choose "Run as administrator".
  pause
  exit /b 1
)
echo.
echo [1/5] Installing Python 3.12 and the libraries (needs internet, about 5-10 minutes)...
tools\uv.exe sync --directory server --no-dev --frozen
if errorlevel 1 (
  echo SETUP FAILED at step 1. Check the internet connection and run this again.
  pause
  exit /b 1
)
echo.
echo [2/5] Data folder, certificate, speech and voice check...
tools\uv.exe run --directory server --no-dev --frozen python -m englishlab.setup_check
if errorlevel 1 (
  echo SETUP FAILED at step 2. Take a photo of this window and send it.
  pause
  exit /b 1
)
echo.
echo [3/5] Opening the firewall for the lab (ports 443 and 8080)...
netsh advfirewall firewall delete rule name="English Lab" >nul 2>&1
netsh advfirewall firewall add rule name="English Lab" dir=in action=allow protocol=TCP localport=443,8080 >nul
echo.
echo [4/5] Trusting the lab certificate on this PC, and the name englishlab.local...
certutil -addstore -f Root deploy\client-files\rootCA.cer >nul
findstr /c:"englishlab.local" %SystemRoot%\System32\drivers\etc\hosts >nul || echo 127.0.0.1 englishlab.local>>%SystemRoot%\System32\drivers\etc\hosts
echo.
echo [5/5] Starting the server automatically when the PC starts...
schtasks /delete /tn "English Lab Server" /f >nul 2>&1
schtasks /create /tn "English Lab Server" /sc onstart /ru SYSTEM /rl HIGHEST /tr "\"%CD%\deploy\run-server-forever.bat\"" /f >nul
if errorlevel 1 (
  echo Could not create the start-up task. You can still start the server with 2-start-server.bat.
) else (
  schtasks /run /tn "English Lab Server" >nul
)
echo.
echo ===== SETUP DONE =====
echo The server is starting in the background. On this PC open:  https://englishlab.local/
echo The first time, the app asks you to create the admin account.
echo.
echo For each student PC: copy the folder deploy\client-files to a USB stick,
echo then on that PC right-click client-setup.bat and choose "Run as administrator".
pause
