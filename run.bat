@echo off
rem Starts ATS Trucker Life from source (no EXE needed).
rem 0.74.2: an installed copy has its own Python next to the app (..\runtime); a dev / source copy uses the system one.
cd /d "%~dp0"
rem 0.74.9: TruckerLife.exe = the same Python with our name and icon (Task Manager, taskbar); the app makes it itself.
if exist "%~dp0..\runtime\TruckerLife.exe" (
  start "" "%~dp0..\runtime\TruckerLife.exe" -m companion.ade desktop
) else if exist "%~dp0..\runtime\pythonw.exe" (
  start "" "%~dp0..\runtime\pythonw.exe" -m companion.ade desktop
) else (
  start "" pyw -3 -m companion.ade desktop
)
