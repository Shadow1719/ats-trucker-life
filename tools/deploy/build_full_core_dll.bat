@echo off
rem 0.77.0: the FULL core DLL (dev / licensed PCs) in the dev build folder - build_full_core.py then signs and uploads it
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cmake --build C:\ade\probe-build\build --config Release || exit /b 1
echo FULL-CORE-OK
