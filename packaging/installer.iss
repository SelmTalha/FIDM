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

[Messages]
; The uninstaller's question says exactly what is removed (and what is not).
english.ConfirmUninstall=FIDM will be removed from this computer completely.%n%nDeleted:%n  • the program files and shortcuts%n  • settings, the download list and history, schedules and log files%n  • the browser connection, the Windows startup entry and update files%n%nYour downloaded files are NOT deleted; they stay where they are.%n%nUninstall FIDM and all of its data?
turkish.ConfirmUninstall=FIDM bu bilgisayardan tamamen kaldırılacak.%n%nSilinecekler:%n  • program dosyaları ve kısayollar%n  • ayarlar, indirme listesi ve geçmişi, zamanlayıcı ve kayıt (log) dosyaları%n  • tarayıcı bağlantısı, Windows başlangıç kaydı ve güncelleme dosyaları%n%nİndirdiğin dosyalar SİLİNMEZ, oldukları yerde kalır.%n%nFIDM ve tüm verileri kaldırılsın mı?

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
; The uninstaller in the program folder too, under a clear name.
Name: "{app}\{cm:Uninstall}"; Filename: "{uninstallexe}"; Comment: "{cm:Uninstall}"
Name: "{autodesktop}\FIDM"; Filename: "{app}\{#AppExe}"; Comment: "{#AppFullName}"; Tasks: desktopicon

[Run]
; Per-user settings go to the user who ran the installer, not the admin account.
Filename: "{app}\{#AppExe}"; Parameters: "--register-browser"; Flags: runasoriginaluser waituntilterminated; Tasks: browser
Filename: "{app}\{#AppExe}"; Parameters: "--enable-autostart"; Flags: runasoriginaluser waituntilterminated; Tasks: startup
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,FIDM}"; Flags: postinstall nowait skipifsilent runasoriginaluser
Filename: "{app}\{#AppExe}"; Flags: nowait runasoriginaluser; Check: RelaunchRequested

[UninstallRun]
; Removes the browser helper registration and the Windows startup entry.
; FIDM's data folder is deleted afterwards ([Code]); downloads are kept.
Filename: "{app}\{#AppExe}"; Parameters: "--unregister"; Flags: runhidden waituntilterminated; RunOnceId: "FIDMCleanup"

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
// /RELAUNCH=1 (sent by FIDM's own updater): start FIDM again after a silent update.
function RelaunchRequested: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;

// ---- Uninstall: nothing of FIDM is left behind, except the user's downloads ----

procedure StopFIDM;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM FIDM.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM fidm-host.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

// True when a path in config.json (the download folder or FFmpeg) is inside
// the data folder: then only FIDM's own files there are deleted.
function UserFilesInside(DataDir: String): Boolean;
var
  Text: AnsiString;
  S: String;
begin
  Result := False;
  if LoadStringFromFile(DataDir + '\config.json', Text) then
  begin
    S := String(Text);
    StringChangeEx(S, '\\', '\', True);
    Result := Pos(Lowercase(DataDir + '\'), Lowercase(S)) > 0;
  end;
end;

procedure DeleteDataFolder(DataDir: String);
begin
  if not DirExists(DataDir) then
    exit;
  if UserFilesInside(DataDir) then
  begin
    DeleteFile(DataDir + '\config.json');
    DeleteFile(DataDir + '\fidm.db');
    DeleteFile(DataDir + '\fidm.db-wal');
    DeleteFile(DataDir + '\fidm.db-shm');
    DeleteFile(DataDir + '\fidm.db-journal');
    DeleteFile(DataDir + '\ipc.key');
    DeleteFile(DataDir + '\schedules.json');
    DelTree(DataDir + '\logs', True, True, True);
    DelTree(DataDir + '\native-host', True, True, True);
    DelTree(DataDir + '\components', True, True, True);
    RemoveDir(DataDir);
  end
  else
    DelTree(DataDir, True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  AppDir: String;
begin
  if CurUninstallStep = usUninstall then
    StopFIDM;
  if CurUninstallStep = usPostUninstall then
  begin
    DeleteDataFolder(ExpandConstant('{userappdata}\FIDM'));
    DelTree(AddBackslash(GetTempDir) + 'FIDM-update', True, True, True);
    // Files FIDM created next to itself; only a folder named FIDM is removed whole.
    AppDir := ExpandConstant('{app}');
    if CompareText(ExtractFileName(RemoveBackslashUnlessRoot(AppDir)), 'FIDM') = 0 then
      DelTree(AppDir, True, True, True)
    else
      RemoveDir(AppDir);
  end;
end;
