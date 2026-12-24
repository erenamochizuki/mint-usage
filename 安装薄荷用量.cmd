@echo off
setlocal
chcp 65001 >nul
set "NoDefaultCurrentDirectoryInExePath=1"
python.exe -I -B -X utf8 "%~dp0manage.py" install
set "mint_exit=%errorlevel%"
if not defined MINT_NO_PAUSE pause
exit /b %mint_exit%
