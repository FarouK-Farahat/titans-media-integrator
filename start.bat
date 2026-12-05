@echo off
title Titans Media Integrator
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py
if not exist .venv (
  echo Creating virtual environment...
  %PY% -m venv .venv || goto nopy
)
call .venv\Scripts\activate.bat
echo Installing packages (first time takes a minute)...
python -m pip install -q -r requirements.txt || goto fail
if not exist .env copy .env.example .env >nul
start "" cmd /c "timeout /t 5 >nul & start http://localhost:8000"
echo.
echo  Titans Media Integrator is running at http://localhost:8000
echo  Keep this window open. Close it to stop the app.
echo.
python -m uvicorn backend.main:app
pause
goto :eof
:nopy
echo Python was not found. Install Python 3.12 from python.org, tick "Add python.exe to PATH", then run this again.
pause
goto :eof
:fail
echo Installing packages failed. Check your internet connection and run this again.
pause
