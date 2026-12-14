@echo off
rem Windows desktop - Q drive settings contrast update
setlocal
cd /d "%~dp0"
python -m venv .desktop-build || exit /b 1
call .desktop-build\Scripts\activate.bat || exit /b 1
python -m pip install -r requirements.txt pyinstaller tzdata psutil || exit /b 1
python -m compileall -q desktop.py || exit /b 1
python desktop.py --verify || exit /b 1
python -m PyInstaller --onefile --name HWDesktop --collect-all streamlit --collect-data plotly --collect-data tzdata --add-data "desktop.py;." --add-data "classic_cloud/assets;classic_cloud/assets" desktop.py || exit /b 1
dist\HWDesktop.exe --verify || exit /b 1
python desktop_smoke.py dist\HWDesktop.exe || exit /b 1
