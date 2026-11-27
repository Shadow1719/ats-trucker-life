@echo off
rem Builds ATSTruckerLife.exe (ATS Trucker Life, formerly ATS Driver Expenses) into dist\ (one-time: installs PyInstaller).
cd /d "%~dp0"
py -3 -m pip install --upgrade pyinstaller || goto :fail
py -3 tools\deploy\make_version_file.py || goto :fail
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name ATSTruckerLife --version-file version_info.txt --paths . --paths tools/scs-defs ^
  --add-data "companion/probe_ui;companion/probe_ui" --add-data "companion/rules.example.json;companion" --add-data "companion/assets;companion/assets" --add-data "companion/data;companion/data" --add-data "companion/web;companion/web" --icon companion/assets/icon.ico ^
  --collect-all webview --copy-metadata pywebview --collect-all clr_loader --hidden-import clr ^
  --hidden-import hashfs --hidden-import companion.probe_dashboard --hidden-import companion.ui_api --hidden-import companion.desktop_ui ^
  --hidden-import companion.cab_detect --hidden-import companion.tachograph --hidden-import companion.voice ^
  --hidden-import companion.hotkey --hidden-import companion.i18n --hidden-import companion.save_fields ^
  --hidden-import companion.cli --hidden-import companion.accessories --hidden-import companion.cabin_catalog --hidden-import companion.autostart --hidden-import companion.shortcut --hidden-import companion.fleet --hidden-import companion.economy --hidden-import companion.needs --hidden-import companion.instance --hidden-import companion.cb_radio --hidden-import companion.radio_fx --hidden-import companion.cb_library --hidden-import companion.traffic --hidden-import companion.inspection --hidden-import companion.reactions --hidden-import companion.region --hidden-import miniaudio --hidden-import companion.save_editor_functional.editor companion/ade_launcher.py || goto :fail
echo.
echo Gata: %~dp0dist\ATSTruckerLife.exe
pause
exit /b 0
:fail
echo Build esuat. Trimite-mi textul de mai sus.
pause
exit /b 1
