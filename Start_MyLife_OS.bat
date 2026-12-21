@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto nopy
if not exist ".venv\Scripts\python.exe" (
  py -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import flask, flask_sqlalchemy" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" launcher.py
if errorlevel 1 goto failed
exit /b
:nopy
echo Python launcher was not found. Install Python 3 and try again.
pause
exit /b 1
:failed
echo Startup failed. Review the message above.
pause
exit /b 1


