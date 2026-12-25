@echo off
cd /d "%~dp0"
py -3.12 -m monitor run
if errorlevel 1 goto finish
py -3.12 study.py
if errorlevel 1 goto finish
py -3.12 -m unittest -q
:finish
pause
