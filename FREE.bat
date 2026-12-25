@echo off
cd /d "%~dp0"
py -3.12 -X utf8 push_reader.py --watch
if errorlevel 1 pause
