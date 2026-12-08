#define AppName "فهرس المكتبة"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{54B4237B-150C-4C58-A558-C7D0EAF58A12}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Kitab Archive
DefaultDirName={autopf}\KitabArchive
DefaultGroupName={#AppName}
OutputDir=dist
OutputBaseFilename=KitabArchive-Setup
SetupIconFile=assets\library.ico
UninstallDisplayIcon={app}\KitabArchive.exe
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "إنشاء اختصار على سطح المكتب"; GroupDescription: "الاختصارات:"; Flags: unchecked

[Files]
Source: "dist\KitabArchive.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\KitabArchive.exe"; IconFilename: "{app}\KitabArchive.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\KitabArchive.exe"; IconFilename: "{app}\KitabArchive.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\KitabArchive.exe"; Description: "تشغيل فهرس المكتبة"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Keep %LOCALAPPDATA%\KitabArchive so uninstalling or updating never deletes the library database.
