@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "RC=1"
if not exist "edge_probe.py" (
  echo Extract the entire Speculator ZIP first.
  goto finish
)
if not exist ".edge-env\Scripts\python.exe" (
  py -3.12 -m venv .edge-env
  if errorlevel 1 python -m venv .edge-env
)
set "PY=.edge-env\Scripts\python.exe"
if not exist "%PY%" (
  echo Install Python 3.12 from python.org with the Python launcher.
  goto finish
)
"%PY%" -c "from importlib.metadata import version; assert version('playwright')=='1.56.0'" 2>nul
if errorlevel 1 (
  "%PY%" -m pip install --disable-pip-version-check playwright==1.56.0
  if errorlevel 1 goto finish
)
if /i "%~1"=="--offline" goto offline
"%PY%" -X utf8 edge_probe.py
set "RC=%errorlevel%"
goto finish
:offline
"%PY%" -X utf8 edge_probe.py --offline
set "RC=%errorlevel%"
:finish
echo Exit code: %RC%
if /i not "%~1"=="--offline" pause
exit /b %RC%
