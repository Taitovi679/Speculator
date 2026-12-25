@echo off
cd /d "%~dp0"
py -3.12 -X utf8 update_pepper.py
if errorlevel 1 pause
