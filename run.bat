@echo off
REM Double-click this file to start Sadaqah Circle on Windows.
cd /d "%~dp0"
title Sadaqah Circle

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (
  echo Python is not installed. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during installation. Then run this file again.
  pause & exit /b 1
)

if not exist venv (
  echo First run: preparing the app. This takes a minute...
  %PY% -m venv venv || (echo Could not create the virtual environment. & pause & exit /b 1)
)
call venv\Scripts\activate.bat
python -m pip install --disable-pip-version-check -q -r requirements.txt || (
  echo Could not install the required packages. Check your internet connection and try again.
  pause & exit /b 1
)

python manage.py setup || (pause & exit /b 1)

echo.
echo  Sadaqah Circle is running at  http://127.0.0.1:8000
echo  Keep this window open. Press Ctrl+C to stop.
echo.
start "" http://127.0.0.1:8000/login
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
