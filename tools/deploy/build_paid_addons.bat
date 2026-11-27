@echo off
rem 2026-11-04 (step 4): the paid addons compiled with Nuitka and signed (tools\deploy\build_paid_addons.py).
rem Output: C:\ade\paid-addons\<id>-<version>.tladdon. Pass --upload to put them on the licence server.
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0\..\.."
python tools\deploy\build_paid_addons.py %* || exit /b 1
echo PAID-NUITKA-OK
