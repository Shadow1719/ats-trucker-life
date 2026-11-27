@echo off
rem Started by Trucker Life Core (autostart.txt) when ATS loads. Ask Task Scheduler to start the app, so it is NOT part of the
rem game's Steam job (a companion inside that job kept Steam from starting ATS again after it was closed).
rem No task (yet): start it directly, as before.
schtasks /run /tn "ATS Trucker Life" >nul 2>&1 || start "" "%~dp0run.bat"

exit
