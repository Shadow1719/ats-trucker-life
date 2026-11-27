@echo off
rem 0.74.26 (docs/FRAMEWORK.md): Trucker Life compiled with Nuitka - the Framework EXE (only what base_main reaches;
rem no addon code can reach it) and each free addon compiled on its own and signed (tools\deploy\build_framework.py).
rem Output: C:\ade\nuitka-base\base_launcher.dist (+ addons\<id>). Same traps as build_nuitka.bat (memory nuitka-build):
rem no webview options (Nuitka's own pywebview plugin). Pass --skip-host to rebuild only the addons.
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0\..\.."
python tools\deploy\build_framework.py --out C:\ade\base-build --dist C:\ade\nuitka-base %* || exit /b 1
echo NUITKA-OK
