@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
if "%~1"=="" (
  echo Watching Downloads for speculator-edge-*.json. Ctrl+C to stop.
  py -3.12 -X utf8 edge_import.py --watch "%USERPROFILE%\Downloads"
) else (
  py -3.12 -X utf8 edge_import.py "%~1"
)
pause
