@echo off
rem Trucker Life cab phone: Blender 3.6 + SCS Blender Tools 2.4.1 -> phone.pim/.pit, then SCS conversion tools 2.21
rem Output (game format): C:\ade\tools-scs\conv\phone\project\@cache\vehicle\truck\share\trucker_life\
set BLENDER_USER_SCRIPTS=C:\ade\tools-scs\bl_user
"C:\ade\tools-scs\blender36\blender.exe" -b --factory-startup -P "C:\ade\tools-scs\phone\build_phone.py" || exit /b 1
rem resconvert takes roots relative to the conversion tools package and must run from its tools folder
cd /d "C:\ade\tools-scs\conv\bin\win_x64\tools"
"C:\ade\tools-scs\conv\bin\win_x64\tools\resconvert.exe" -update -root ../phone/project
exit /b %ERRORLEVEL%
