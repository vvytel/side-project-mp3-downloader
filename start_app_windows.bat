@echo off
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" goto launch

echo First run, setting up (this takes a minute)...
python -m venv venv
if errorlevel 1 goto nopython
venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto pipfail

:launch
start "" "venv\Scripts\pythonw.exe" gui.py
exit /b 0

:nopython
echo.
echo Could not create the environment. Python 3 must be installed from
echo https://www.python.org/downloads/  (tick "Add python.exe to PATH").
pause
exit /b 1

:pipfail
echo.
echo Installing the requirements failed. Check your internet connection and try again.
pause
exit /b 1
