@echo off
rem Spoken English for Madrasah - run ONCE on each STUDENT PC (Windows 7, 10 or 11).
rem Keep this file together with rootCA.cer and server-ip.txt (from the server's deploy\client-files folder).
rem Right-click and choose "Run as administrator".
setlocal EnableDelayedExpansion
pushd "%~dp0"
net session >nul 2>&1
if errorlevel 1 (
  echo Please right-click client-setup.bat and choose "Run as administrator".
  pause
  exit /b 1
)
if not exist rootCA.cer if exist EnglishLab-rootCA.cer copy /y EnglishLab-rootCA.cer rootCA.cer >nul
if not exist rootCA.cer (
  echo rootCA.cer is missing. Copy the whole client-files folder from the server.
  pause
  exit /b 1
)
set "SERVER="
if exist server-ip.txt set /p SERVER=<server-ip.txt
echo.
echo ===== Spoken English for Madrasah: student PC setup =====
echo.
echo Server address found: %SERVER%
set /p "ANS=Press Enter to use it, or type the server's address: "
if not "%ANS%"=="" set "SERVER=%ANS%"
if "%SERVER%"=="" (
  echo No server address. Stopping.
  pause
  exit /b 1
)

echo.
echo How is this PC connected?
echo   1 = Lab cable with a fixed address (lab plan 192.168.50.x, seat number needed)
echo   2 = Automatic address (Wi-Fi, or a cable to a router)  [usual choice]
set "NET=2"
set /p "NET=Type 1 or 2 and press Enter [2]: "
if "%NET%"=="1" (
  set /p "SEAT=Seat number (1-24): "
  set /a IPEND=10+!SEAT!
  set "MYIP=192.168.50.!IPEND!"
  set "DONE="
  for %%n in ("Ethernet" "Local Area Connection") do (
    if not defined DONE (
      netsh interface ipv4 set address name=%%n static !MYIP! 255.255.255.0 >nul 2>&1 && set "DONE=%%~n"
    )
  )
  if defined DONE (
    echo This PC is now !MYIP! on "!DONE!".
  ) else (
    echo Could not set the address automatically. Set !MYIP! / 255.255.255.0 by hand.
    netsh interface show interface
  )
)

echo.
echo [1/4] Trusting the lab certificate...
certutil -addstore -f Root rootCA.cer >nul
if errorlevel 1 (echo FAILED to add the certificate.) else (echo ok)

echo [2/4] Pointing englishlab.local to %SERVER%...
set "HOSTS=%SystemRoot%\System32\drivers\etc\hosts"
findstr /v /c:"englishlab.local" "%HOSTS%" > "%TEMP%\hosts.new"
echo %SERVER% englishlab.local>> "%TEMP%\hosts.new"
copy /y "%TEMP%\hosts.new" "%HOSTS%" >nul
ipconfig /flushdns >nul
echo ok

echo [3/4] Allowing the microphone and camera for the lab app in Chrome and Edge...
for %%k in ("HKLM\SOFTWARE\Policies\Google\Chrome" "HKLM\SOFTWARE\Policies\Microsoft\Edge") do (
  reg add "%%~k\AudioCaptureAllowedUrls" /v 1 /t REG_SZ /d "https://englishlab.local" /f >nul
  reg add "%%~k\VideoCaptureAllowedUrls" /v 1 /t REG_SZ /d "https://englishlab.local" /f >nul
)
echo ok

echo [4/4] Desktop shortcut "Spoken English for Madrasah"...
set "BROWSER="
for %%b in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LocalAppData%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe") do (
  if not defined BROWSER if exist %%b set "BROWSER=%%~b"
)
if not defined BROWSER (
  echo Chrome or Edge was not found. Install Chrome 109 or later, then run this again.
) else (
  set "VBS=%TEMP%\el_shortcut.vbs"
  > "!VBS!" echo Set s = CreateObject("WScript.Shell"^)
  >>"!VBS!" echo Set l = s.CreateShortcut(s.ExpandEnvironmentStrings("%%PUBLIC%%"^) ^& "\Desktop\Spoken English for Madrasah.lnk"^)
  >>"!VBS!" echo l.TargetPath = "!BROWSER!"
  >>"!VBS!" echo l.Arguments = "--app=https://englishlab.local/"
  >>"!VBS!" echo l.IconLocation = "!BROWSER!,0"
  >>"!VBS!" echo l.Save
  cscript //nologo "!VBS!"
  del "!VBS!"
  echo ok
)

echo.
echo ===== DONE =====
echo Close ALL Chrome/Edge windows, then double-click "Spoken English for Madrasah" on the desktop.
echo It opens https://englishlab.local/ with no security warning.
pause
