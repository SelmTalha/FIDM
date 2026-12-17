@echo off
rem FIDM launcher: double-click to open the FIDM window from the source folder.
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.11 or newer from https://www.python.org
    echo and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

rem Install the required packages the first time (or if they are missing).
python -c "import PySide6, httpx" >nul 2>nul
if errorlevel 1 (
    echo Installing FIDM's packages, this happens only once...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installing the packages failed. See the messages above.
        pause
        exit /b 1
    )
)

rem pythonw starts the window without a console; fall back to python.
for /f "delims=" %%P in ('python -c "import sys, os; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"') do set "PYW=%%P"
if exist "%PYW%" (
    start "" "%PYW%" -m desktop.main
) else (
    start "" python -m desktop.main
)
endlocal
