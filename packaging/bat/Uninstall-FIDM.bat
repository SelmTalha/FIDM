@echo off
rem FIDM - Free Internet Download Manager : removes a batch installation.
rem Your downloads and FIDM's settings (%APPDATA%\FIDM) are kept.
rem   Uninstall-FIDM.bat /quiet   no question, for scripts
setlocal EnableExtensions
title Uninstall FIDM
color 0A
set "QUIET=0"
for %%A in (%*) do if /i "%%~A"=="/quiet" set "QUIET=1"
set "TARGET=%~dp0"
set "TARGET=%TARGET:~0,-1%"
set "SCOPE=machine"
echo "%TARGET%" | findstr /i /l /c:"%LOCALAPPDATA%" >nul && set "SCOPE=user"
if "%SCOPE%"=="machine" (
    net session >nul 2>&1
    if errorlevel 1 (
        powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Start-Process -FilePath $env:ComSpec -ArgumentList ('/c \"\"' + '%~f0' + '\"\"') -Verb RunAs -ErrorAction Stop } catch { exit 1 }"
        exit /b 0
    )
    set "UNINSTALL_KEY=HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\FIDM-batch"
    set "MENU=%ProgramData%\Microsoft\Windows\Start Menu\Programs\FIDM"
    set "DESKTOP=%PUBLIC%\Desktop"
) else (
    set "UNINSTALL_KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\FIDM-batch"
    set "MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\FIDM"
    set "DESKTOP="
)
echo.
echo    This removes FIDM from "%TARGET%".
echo    Your downloads and settings are kept.
echo.
if "%QUIET%"=="0" (
    choice /c YN /m "   Uninstall FIDM"
    if errorlevel 2 exit /b 0
)
taskkill /im FIDM.exe /f >nul 2>&1
taskkill /im fidm-host.exe /f >nul 2>&1
if exist "%TARGET%\FIDM.exe" "%TARGET%\FIDM.exe" --unregister
if defined DESKTOP del /q "%DESKTOP%\FIDM.lnk" >nul 2>&1
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do del /q "%%D\FIDM.lnk" >nul 2>&1
rmdir /s /q "%MENU%" >nul 2>&1
reg delete "%UNINSTALL_KEY%" /f >nul 2>&1
echo    FIDM was removed.
rem The folder holds this script, so it is deleted after the script ends.
start "" /min cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q "%TARGET%""
if "%QUIET%"=="0" timeout /t 3 /nobreak >nul
exit /b 0
