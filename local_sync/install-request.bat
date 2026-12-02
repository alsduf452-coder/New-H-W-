@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Setup complete. Run start-request.bat.
pause
exit /b 0
:fail
echo Install Python 3.12 and check network access.
pause
exit /b 1
