@echo off
rem 0.9.47: the Trucker Life Base core (-DTL_BASE=ON) in its own build folder; dev's build folder is never touched
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist C:\ade\probe-build\build-base\CMakeCache.txt (
  cmake -S C:\ade\src\ats-driver-expenses-dev\tools\spf-probe -B C:\ade\probe-build\build-base -G "Visual Studio 17 2022" -A x64 -DTL_BASE=ON -DSPF_SOURCE_DIR=C:/ade/probe-build/spf-src-125 -DWALK_PHYSX_ROOT=C:/ade/gpt-work/walk_poc/physx || exit /b 1
)
cmake --build C:\ade\probe-build\build-base --config Release || exit /b 1
echo BASE-CORE-OK
