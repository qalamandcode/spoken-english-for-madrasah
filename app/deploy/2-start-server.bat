@echo off
rem Spoken English for Madrasah - start the server in this window (if the background start-up task is not used).
rem Keep this window open while the lab is in use.
pushd "%~dp0.."
rem Python and its libraries live inside the app folder, so every Windows account can run it.
set "UV_PYTHON_INSTALL_DIR=%CD%\python"
set "UV_CACHE_DIR=%CD%\uv-cache"
title Spoken English for Madrasah server
tools\uv.exe run --directory server --no-dev --frozen --offline python -m englishlab.run
echo.
echo The server stopped. If it says the address is already in use, the server is
echo already running in the background: just open https://englishlab.local/
pause
