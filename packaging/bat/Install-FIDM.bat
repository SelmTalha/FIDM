@echo off
rem ===========================================================================
rem  FIDM - Free Internet Download Manager : batch installer
rem
rem  Inside FIDM-Portable.zip: installs the FIDM folder next to this file.
rem  On its own: downloads FIDM-Portable.zip from the latest GitHub release,
rem  checks it against the release's SHA256SUMS.txt and installs it.
rem
rem  Install-FIDM.bat            Program Files (asks for administrator rights)
rem  Install-FIDM.bat /user      your user folder, no administrator rights
rem  Install-FIDM.bat /nostart   do not start FIDM at the end
rem  Install-FIDM.bat /quiet     no pause at the end (for scripts)
rem ===========================================================================
setlocal EnableExtensions EnableDelayedExpansion
title FIDM Setup
color 0A

set "REPO=SelmTalha/FIDM"
set "BASE_URL=https://github.com/%REPO%/releases/latest/download"
rem FIDM_BASE_URL can point to another copy of the release files (mirrors, tests).
if defined FIDM_BASE_URL set "BASE_URL=%FIDM_BASE_URL%"
set "SCOPE=machine"
set "START=1"
set "QUIET=0"
set "ELEVATED=0"
for %%A in (%*) do (
    if /i "%%~A"=="/user" set "SCOPE=user"
    if /i "%%~A"=="/nostart" set "START=0"
    if /i "%%~A"=="/quiet" set "QUIET=1"
    if /i "%%~A"=="/elevated" set "ELEVATED=1"
)

echo.
echo     ######  ####  ######   ##     ##
echo     ##       ##   ##   ##  ###   ###
echo     #####    ##   ##   ##  ## # # ##
echo     ##       ##   ##   ##  ##  #  ##
echo     ##      ####  ######   ##     ##
echo.
echo     Free Internet Download Manager - Setup
echo     -----------------------------------------------------------
echo.

if /i "%PROCESSOR_ARCHITECTURE%"=="x86" if not defined PROCESSOR_ARCHITEW6432 (
    echo     [X] FIDM needs 64-bit Windows 10 or 11.
    goto :fail
)

if "%SCOPE%"=="machine" (
    net session >nul 2>&1
    if errorlevel 1 (
        if "%ELEVATED%"=="1" (
            echo     [X] Administrator rights were not granted.
            goto :fail
        )
        echo     Installing to Program Files needs administrator rights.
        echo     Windows will ask for permission. To install without them, run:
        echo         Install-FIDM.bat /user
        echo.
        set "PASS=/elevated"
        if "%START%"=="0" set "PASS=!PASS! /nostart"
        if "%QUIET%"=="1" set "PASS=!PASS! /quiet"
        powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Start-Process -FilePath $env:ComSpec -ArgumentList ('/c \"\"' + '%~f0' + '\" !PASS!\"') -Verb RunAs -ErrorAction Stop } catch { exit 1 }"
        if errorlevel 1 (
            echo     [X] Administrator rights were not granted. Nothing was changed.
            goto :fail
        )
        exit /b 0
    )
    set "TARGET=%ProgramW6432%\FIDM"
    if not defined ProgramW6432 set "TARGET=%ProgramFiles%\FIDM"
    set "UNINSTALL_KEY=HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\FIDM-batch"
    set "MENU=%ProgramData%\Microsoft\Windows\Start Menu\Programs\FIDM"
    set "DESKTOP=%PUBLIC%\Desktop"
) else (
    set "TARGET=%LOCALAPPDATA%\Programs\FIDM"
    set "UNINSTALL_KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\FIDM-batch"
    set "MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\FIDM"
    set "DESKTOP="
)
if not defined DESKTOP for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESKTOP=%%D"

rem --- 1. Find or download the program files --------------------------------
set "SOURCE=%~dp0FIDM"
set "WORK="
if exist "%SOURCE%\FIDM.exe" (
    echo     [1/5] Using the files next to this installer.
    goto :have_files
)
echo     [1/5] Downloading FIDM from github.com/%REPO% ...
set "WORK=%TEMP%\fidm-setup-%RANDOM%%RANDOM%"
mkdir "%WORK%" >nul 2>&1
curl.exe -fL --retry 3 --progress-bar -o "%WORK%\FIDM-Portable.zip" "%BASE_URL%/FIDM-Portable.zip"
if errorlevel 1 (
    echo     [X] The download failed. Check the internet connection, or download
    echo         FIDM-Portable.zip from https://github.com/%REPO%/releases
    goto :fail
)
curl.exe -fsSL --retry 3 -o "%WORK%\SHA256SUMS.txt" "%BASE_URL%/SHA256SUMS.txt"
if errorlevel 1 (
    echo     [X] Could not download the checksum file; nothing was installed.
    goto :fail
)
set "EXPECTED="
for /f "usebackq tokens=1,2" %%H in ("%WORK%\SHA256SUMS.txt") do if /i "%%I"=="FIDM-Portable.zip" set "EXPECTED=%%H"
set "ACTUAL="
for /f "usebackq skip=1 delims=" %%H in (`certutil -hashfile "%WORK%\FIDM-Portable.zip" SHA256`) do if not defined ACTUAL set "ACTUAL=%%H"
if defined ACTUAL set "ACTUAL=!ACTUAL: =!"
if not defined EXPECTED goto :bad_sum
if /i not "!ACTUAL!"=="!EXPECTED!" goto :bad_sum
echo           Checksum OK.
tar -xf "%WORK%\FIDM-Portable.zip" -C "%WORK%"
if errorlevel 1 (
    echo     [X] Could not unpack the download.
    goto :fail
)
set "SOURCE=%WORK%\FIDM"
if not exist "%SOURCE%\FIDM.exe" (
    echo     [X] The download does not contain FIDM.exe.
    goto :fail
)

:have_files
rem --- 2. Close a running FIDM ----------------------------------------------
echo     [2/5] Closing FIDM if it is running ...
taskkill /im FIDM.exe /f >nul 2>&1
taskkill /im fidm-host.exe /f >nul 2>&1
timeout /t 1 /nobreak >nul

rem --- 3. Copy the files ----------------------------------------------------
echo     [3/5] Installing to "%TARGET%" ...
robocopy "%SOURCE%" "%TARGET%" /MIR /NFL /NDL /NJH /NJS /NP /R:2 /W:1 >nul
if errorlevel 8 (
    echo     [X] Copying the files failed.
    goto :fail
)
if exist "%~dp0Uninstall-FIDM.bat" copy /y "%~dp0Uninstall-FIDM.bat" "%TARGET%\Uninstall-FIDM.bat" >nul
if not exist "%TARGET%\Uninstall-FIDM.bat" if exist "%SOURCE%\..\Uninstall-FIDM.bat" copy /y "%SOURCE%\..\Uninstall-FIDM.bat" "%TARGET%\Uninstall-FIDM.bat" >nul

rem --- 4. Shortcuts and the Apps list ---------------------------------------
echo     [4/5] Creating the desktop and Start menu shortcuts ...
if not exist "%MENU%" mkdir "%MENU%"
set "FIDM_TARGET=%TARGET%"
set "FIDM_MENU=%MENU%"
set "FIDM_DESKTOP=%DESKTOP%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = New-Object -ComObject WScript.Shell; foreach ($p in @((Join-Path $env:FIDM_DESKTOP 'FIDM.lnk'), (Join-Path $env:FIDM_MENU 'FIDM.lnk'))) { $l = $s.CreateShortcut($p); $l.TargetPath = (Join-Path $env:FIDM_TARGET 'FIDM.exe'); $l.WorkingDirectory = $env:FIDM_TARGET; $l.Description = 'FIDM - Free Internet Download Manager'; $l.Save() }; $u = $s.CreateShortcut((Join-Path $env:FIDM_MENU 'Uninstall FIDM.lnk')); $u.TargetPath = (Join-Path $env:FIDM_TARGET 'Uninstall-FIDM.bat'); $u.IconLocation = (Join-Path $env:FIDM_TARGET 'FIDM.exe') + ',0'; $u.Save()"
set "VERSION="
for /f "usebackq delims=" %%V in (`powershell -NoProfile -Command "(Get-Item -LiteralPath (Join-Path $env:FIDM_TARGET 'FIDM.exe')).VersionInfo.ProductVersion"`) do set "VERSION=%%V"
reg add "%UNINSTALL_KEY%" /v DisplayName /t REG_SZ /d "FIDM - Free Internet Download Manager" /f >nul
reg add "%UNINSTALL_KEY%" /v DisplayVersion /t REG_SZ /d "%VERSION%" /f >nul
reg add "%UNINSTALL_KEY%" /v Publisher /t REG_SZ /d "FIDM" /f >nul
reg add "%UNINSTALL_KEY%" /v DisplayIcon /t REG_SZ /d "%TARGET%\FIDM.exe" /f >nul
reg add "%UNINSTALL_KEY%" /v InstallLocation /t REG_SZ /d "%TARGET%" /f >nul
reg add "%UNINSTALL_KEY%" /v UninstallString /t REG_SZ /d "\"%TARGET%\Uninstall-FIDM.bat\"" /f >nul
reg add "%UNINSTALL_KEY%" /v QuietUninstallString /t REG_SZ /d "\"%TARGET%\Uninstall-FIDM.bat\" /quiet" /f >nul
reg add "%UNINSTALL_KEY%" /v URLInfoAbout /t REG_SZ /d "https://github.com/%REPO%" /f >nul
reg add "%UNINSTALL_KEY%" /v NoModify /t REG_DWORD /d 1 /f >nul
reg add "%UNINSTALL_KEY%" /v NoRepair /t REG_DWORD /d 1 /f >nul

rem --- 5. Browser connection ------------------------------------------------
echo     [5/5] Connecting FIDM to Chrome, Brave, Edge and Firefox ...
"%TARGET%\FIDM.exe" --register-browser

if defined WORK rmdir /s /q "%WORK%" >nul 2>&1
echo.
echo     -----------------------------------------------------------
echo     FIDM %VERSION% is installed in "%TARGET%".
echo.
echo     Next: load the browser extension. In FIDM open "Browser" and
echo     follow the steps, or read
echo     https://github.com/%REPO%#-browser-extension
echo     -----------------------------------------------------------
echo.
if "%START%"=="1" start "" "%TARGET%\FIDM.exe"
if "%QUIET%"=="0" pause
endlocal
exit /b 0

:bad_sum
echo     [X] The downloaded file does not match its checksum. Nothing was installed.

:fail
if defined WORK if exist "%WORK%" rmdir /s /q "%WORK%" >nul 2>&1
echo.
if "%QUIET%"=="0" pause
exit /b 1
