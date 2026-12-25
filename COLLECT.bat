@echo off
cd /d "%~dp0"
echo Pepper + Avito: private\pepper and private\avito. Ctrl+C to stop.
py -3.12 -X utf8 collector.py --watch 60
if errorlevel 1 pause
