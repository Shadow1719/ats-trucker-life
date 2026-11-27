@echo off
rem 0.74.25.36: the app compiled to native code with Nuitka (the source is not shipped as readable .py files).
rem pywebview is left to Nuitka's own plugin (naming its modules here conflicts with it).
rem Standalone folder build into C:\ade\nuitka-build\ade_launcher.dist (MSVC, nothing downloaded during the build).
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0\..\.."
set PYTHONPATH=%CD%;%CD%\tools\scs-defs
python -m nuitka companion\ade_launcher.py ^
  --standalone --msvc=latest --jobs=4 ^
  --output-dir=C:\ade\nuitka-build ^
  --windows-console-mode=disable ^
  --windows-icon-from-ico=companion\assets\icon.ico ^
  --enable-plugin=tk-inter ^
  --include-package=companion --include-module=hashfs ^
  --nofollow-import-to=*.test_* --nofollow-import-to=companion.test_* ^
  --include-package=clr_loader --include-package-data=clr_loader ^
  --include-module=clr --include-module=miniaudio ^
  --include-data-dir=companion\probe_ui=companion\probe_ui ^
  --include-data-dir=companion\assets=companion\assets ^
  --include-data-dir=companion\data=companion\data ^
  --include-data-dir=companion\web=companion\web ^
  --include-data-files=companion\rules.example.json=companion\rules.example.json ^
  --report=C:\ade\nuitka-build\report.xml ^
  || exit /b 1
echo NUITKA-OK
