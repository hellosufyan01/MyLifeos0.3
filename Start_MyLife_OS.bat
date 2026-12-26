@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if errorlevel 1 goto missing_python
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)" >nul 2>&1
if errorlevel 1 goto old_python

if not exist ".venv\Scripts\python.exe" (
  echo Creating the private MyLifeOS Python environment...
  py -3 -m venv .venv
  if errorlevel 1 goto setup_failed
)

".venv\Scripts\python.exe" -c "import flask, flask_sqlalchemy, tzdata" >nul 2>&1
if errorlevel 1 (
  echo Installing the required Python packages. Internet access is needed the first time.
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --force-reinstall -r requirements.txt
  if errorlevel 1 goto setup_failed
)

if "%MYLIFE_CHECK%"=="1" goto check
if "%MYLIFE_DEMO%"=="1" goto demo

rem Always use this checkout's local SQLite database for the one-click experience.
if "%MYLIFE_TEST_SERVER%"=="1" goto launch
set "DATABASE_URL="
set "MYLIFE_DATABASE="
set "MYLIFE_NO_BROWSER="
if "%MYLIFE_PHONE_LAUNCH%"=="1" goto launch
set "MYLIFE_HOST=127.0.0.1"
set "MYLIFE_PORT=5052"
:launch
echo Starting MyLifeOS. Your local data stays in this project folder.
".venv\Scripts\python.exe" launcher.py
if errorlevel 1 goto run_failed
exit /b 0

:demo
echo Starting the MyLifeOS demo with made-up data.
".venv\Scripts\python.exe" tools\run_demo.py
if errorlevel 1 goto run_failed
exit /b 0

:check
".venv\Scripts\python.exe" tools\check_services.py
pause
exit /b 0

:missing_python
echo Python 3.11 or later was not found. Install Python 3 from https://www.python.org/downloads/windows/.
echo Keep the Python Launcher (py) option enabled, then double-click this file again.
pause
exit /b 1

:old_python
echo Python 3.11 or later is required. Install a current Python 3 release and try again.
pause
exit /b 1

:setup_failed
echo MyLifeOS setup could not finish. Check your internet connection and the error above, then try again.
pause
exit /b 1

:run_failed
echo MyLifeOS stopped with an error. Review the message above.
pause
exit /b 1
