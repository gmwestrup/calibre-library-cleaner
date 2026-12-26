@echo off
rem Builds dist\CalibreLibraryCleaner.exe  (needs Python 3.12 from python.org)
setlocal
cd /d "%~dp0"

echo Installing build requirements...
py -m pip install --upgrade pip
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

taskkill /f /im CalibreLibraryCleaner.exe >nul 2>&1
if exist dist\CalibreLibraryCleaner.exe del /q dist\CalibreLibraryCleaner.exe

echo Building...
py -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name CalibreLibraryCleaner ^
  --icon assets\icon.ico ^
  --add-data "assets;assets" ^
  calibre_library_cleaner.pyw
if errorlevel 1 goto :fail

echo.
echo Done:  %~dp0dist\CalibreLibraryCleaner.exe
pause
exit /b 0

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
