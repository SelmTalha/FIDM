@echo off
rem FIDM - Free Internet Download Manager : removes a batch installation.
rem Removes the program, shortcuts, browser connection, startup entry and
rem FIDM's data (%APPDATA%\FIDM: settings, download list, logs). Your
rem downloaded files are kept.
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
echo    FIDM will be removed from this computer completely.
echo.
echo    Deleted:
echo      - the program files and shortcuts ("%TARGET%")
echo      - settings, the download list and history, schedules and log files
echo      - the browser connection, the Windows startup entry and update files
echo.
echo    Your downloaded files are NOT deleted; they stay where they are.
echo.
if "%QUIET%"=="0" (
    choice /c YN /m "   Uninstall FIDM and all of its data"
    if errorlevel 2 exit /b 0
)
taskkill /im FIDM.exe /f >nul 2>&1
taskkill /im fidm-host.exe /f >nul 2>&1
if exist "%TARGET%\FIDM.exe" "%TARGET%\FIDM.exe" --unregister
if defined DESKTOP del /q "%DESKTOP%\FIDM.lnk" >nul 2>&1
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do del /q "%%D\FIDM.lnk" >nul 2>&1
rmdir /s /q "%MENU%" >nul 2>&1
reg delete "%UNINSTALL_KEY%" /f >nul 2>&1
rem FIDM's data folder. If a path in config.json (download folder, FFmpeg)
rem points inside it, only FIDM's own files there are deleted.
set "DATA=%APPDATA%\FIDM"
if exist "%DATA%" powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d = $env:DATA; $inside = $false; $c = Join-Path $d 'config.json';" ^
  "if (Test-Path $c) { $t = (Get-Content $c -Raw) -replace '\\\\', '\'; $inside = $t.ToLower().Contains(($d + '\').ToLower()) }" ^
  "if ($inside) { 'config.json','fidm.db','fidm.db-wal','fidm.db-shm','fidm.db-journal','ipc.key','schedules.json','logs','native-host','components' | ForEach-Object { Remove-Item (Join-Path $d $_) -Recurse -Force -ErrorAction SilentlyContinue }; if (-not (Get-ChildItem $d -Force)) { Remove-Item $d -Force } }" ^
  "else { Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue }"
rmdir /s /q "%TEMP%\FIDM-update" >nul 2>&1
echo    FIDM was removed.
rem The folder holds this script, so it is deleted after the script ends.
start "" /min cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q "%TARGET%""
if "%QUIET%"=="0" timeout /t 3 /nobreak >nul
exit /b 0
