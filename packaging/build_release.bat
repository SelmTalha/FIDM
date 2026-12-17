@echo off
rem Builds all release files: dist\FIDM, release\FIDM-Setup-<version>.exe, FIDM-Portable.zip, Install-FIDM.bat, SHA256SUMS.txt.
rem Double-click it, or run it from a terminal. Needs Python 3.11+;
rem the installer step also needs Inno Setup 6 (winget install JRSoftware.InnoSetup).
setlocal
title FIDM build
cd /d "%~dp0.."
where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Install Python 3.11+ from python.org and tick "Add to PATH".
    set "RC=1"
    goto :end
)
python packaging\build_release.py %*
set "RC=%errorlevel%"
:end
rem Keep the window open when started by double-click, so the result can be read.
echo %cmdcmdline% | find /i "%~nx0" >nul && pause
exit /b %RC%