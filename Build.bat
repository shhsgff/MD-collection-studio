@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1
python -m PyInstaller --noconfirm --onedir --windowed --name MDCollectionStudio app.py
if errorlevel 1 exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File bundle_ocr.ps1
if errorlevel 1 exit /b 1
powershell -NoProfile -ExecutionPolicy Bypass -File build_single.ps1
if errorlevel 1 exit /b 1
python smoke_ocr.py dist/MDCollectionStudio dist/MDCollectionStudio-1.1.1-Windows-x64.exe
if errorlevel 1 exit /b 1
pause
