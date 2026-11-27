@echo off
rem ATS Trucker Life - run the companion from source (needs Python 3.10+ on PATH)
cd /d "%~dp0"
python -m companion.ade %*
