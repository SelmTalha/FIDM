; FIDM Windows installer (Inno Setup 6.6 or newer, for the dark wizard).
; Build everything with packaging\build_release.bat; it builds dist\FIDM first
; and passes the version. Compiling this file alone (Inno Setup's editor or
; ISCC) also works once dist\FIDM exists.

#define AppName "FIDM"
#define AppFullName "FIDM - Free Internet Download Manager"
#ifndef AppVersion
  #define AppVersion "2.5.0"
#endif
#define AppPublisher "Selim Talha Çağlar"
#define AppURL "https://github.com/SelmTalha/FIDM"
#define AppExe "FIDM.exe"
#define Art "installer-art\"

#if !FileExists(AddBackslash(SourcePath) + "installer-art\wizard-100.bmp")
  #error The installer artwork is missing. Run packaging\build_release.bat (or python packaging\make_installer_art.py).
#endif
#if !FileExists(AddBackslash(SourcePath) + "..\dist\FIDM\FIDM.exe")
  #error dist\FIDM\FIDM.exe was not found. Run packaging\build_release.bat (it builds the app and then this installer).
#endif

[Setup]
AppId={{6E3B8A52-4F1C-4C7E-9B2D-FD1A0C3E7A41}
AppName={#AppFullName}
AppVersion={#AppVersion}
AppVerName={#AppFullName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
AppCopyright=Copyright (c) 2026 {#AppPublisher} - MIT License
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppFullName}
DefaultDirName={autopf}\FIDM
DefaultGroupName=FIDM
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
SetupIconFile=..\assets\fidm.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppFullName}
; Dark wizard with FIDM's neon artwork (packaging\make_installer_art.py).
WizardStyle=modern dark includetitlebar
WizardSizePercent=110
WizardImageFile={#Art}wizard-100.bmp,{#Art}wizard-125.bmp,{#Art}wizard-150.bmp,{#Art}wizard-175.bmp,{#Art}wizard-200.bmp,{#Art}wizard-225.bmp,{#Art}wizard-250.bmp
WizardSmallImageFile={#Art}wizard-small-100.bmp,{#Art}wizard-small-125.bmp,{#Art}wizard-small-150.bmp,{#Art}wizard-small-175.bmp,{#Art}wizard-small-200.bmp,{#Art}wizard-small-225.bmp,{#Art}wizard-small-250.bmp
Compression=lzma2/ultra64
SolidCompression=yes
OutputDir=..\release
OutputBaseFilename=FIDM-Setup-{#AppVersion}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
english.Browser=Connect FIDM to Chrome, Brave, Edge and Firefox (browser extension helper)
turkish.Browser=FIDM'i Chrome, Brave, Edge ve Firefox'a bağla (tarayıcı eklentisi yardımcısı)
english.Startup=Start FIDM with Windows (in the notification area)
turkish.Startup=FIDM Windows ile başlasın (bildirim alanında)
english.Extras=Extras:
turkish.Extras=Ekstralar:
english.ChromeExtension=Browser extension (Chrome, Brave, Edge)
turkish.ChromeExtension=Tarayıcı eklentisi (Chrome, Brave, Edge)
english.FirefoxExtension=Browser extension (Firefox)
turkish.FirefoxExtension=Tarayıcı eklentisi (Firefox)
english.Uninstall=Uninstall FIDM
turkish.Uninstall=FIDM'i kaldır

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "browser"; Description: "{cm:Browser}"; GroupDescription: "{cm:Extras}"
Name: "startup"; Description: "{cm:Startup}"; GroupDescription: "{cm:Extras}"; Flags: unchecked

[Files]
Source: "..\dist\FIDM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[InstallDelete]
; Old program files from an earlier version (settings and downloads are elsewhere).
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\FIDM\FIDM"; Filename: "{app}\{#AppExe}"; Comment: "{#AppFullName}"
Name: "{autoprograms}\FIDM\{cm:ChromeExtension}"; Filename: "{app}\Chrome Extension"
Name: "{autoprograms}\FIDM\{cm:FirefoxExtension}"; Filename: "{app}\Firefox Extension"
Name: "{autoprograms}\FIDM\{cm:Uninstall}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\FIDM"; Filename: "{app}\{#AppExe}"; Comment: "{#AppFullName}"; Tasks: desktopicon

[Run]
; Per-user settings go to the user who ran the installer, not the admin account.
Filename: "{app}\{#AppExe}"; Parameters: "--register-browser"; Flags: runasoriginaluser waituntilterminated; Tasks: browser
Filename: "{app}\{#AppExe}"; Parameters: "--enable-autostart"; Flags: runasoriginaluser waituntilterminated; Tasks: startup
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,FIDM}"; Flags: postinstall nowait skipifsilent runasoriginaluser
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: RelaunchRequested

[UninstallRun]
; Removes the browser helper registration and the Windows startup entry.
; Downloads and FIDM's settings in %APPDATA%\FIDM are kept.
Filename: "{app}\{#AppExe}"; Parameters: "--unregister"; Flags: runhidden waituntilterminated; RunOnceId: "FIDMCleanup"

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
// /RELAUNCH=1 (sent by FIDM's own updater): start FIDM again after a silent update.
function RelaunchRequested: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
