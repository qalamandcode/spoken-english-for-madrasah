@echo off
rem Started by Windows Task Scheduler when the PC starts. Restarts the server if it stops.
pushd "%~dp0.."
rem Python and its libraries live inside the app folder, so every Windows account can run it.
set "UV_PYTHON_INSTALL_DIR=%CD%\python"
set "UV_CACHE_DIR=%CD%\uv-cache"
:loop
tools\uv.exe run --directory server --no-dev --frozen --offline python -m englishlab.run >> "%~dp0server-log.txt" 2>&1
echo %date% %time% server stopped; restarting in 10 seconds >> "%~dp0server-log.txt"
timeout /t 10 /nobreak >nul
goto loop
