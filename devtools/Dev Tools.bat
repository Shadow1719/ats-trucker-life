@echo off
rem Trucker Life Dev Tools: the debug cards in their own window (the app must be running).
cd /d "%~dp0.."
if exist "%~dp0..\..\runtime\pythonw.exe" (
  start "" "%~dp0..\..\runtime\pythonw.exe" devtools\devtools.py
) else (
  start "" pyw -3 devtools\devtools.py
)
