@echo off
rem Works from the NAS too: the package is copied to a local folder first and run from there.
set "LOCAL=%TEMP%\TruckerLifeLook_package"
if exist "%LOCAL%" rmdir /s /q "%LOCAL%"
mkdir "%LOCAL%"
copy /y "%~dp0TruckerLifeLook.dll" "%LOCAL%\" >nul
copy /y "%~dp0look.ini" "%LOCAL%\" >nul
copy /y "%~dp0install_look.ps1" "%LOCAL%\" >nul
if not exist "%LOCAL%\install_look.ps1" (
  echo Could not copy the package from "%~dp0". Copy the whole folder to your PC and run this file there.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%LOCAL%\install_look.ps1" -Remove
pause