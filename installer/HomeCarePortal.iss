; Inno Setup script for SGH Alexandria — Home Care Portal
#define MyAppName "Home Care Portal"
#define MyAppVersion "2.1.0"
#define MyAppPublisher "Saudi German Hospital Alexandria"
#define MyAppExeName "HomeCarePortal.exe"

[Setup]
AppId={{7A9B2F40-6C3E-4A9E-9D4E-12F5A8E910C2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\SGH Home Care Portal
DefaultGroupName=SGH Home Care Portal
AllowNoIcons=yes
OutputDir=..\dist\installer
OutputBaseFilename=HomeCarePortal_Setup_{#MyAppVersion}
SetupIconFile=..\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Per-user install by default (no administrator approval needed): the program goes to %LOCALAPPDATA%\Programs and
; user data is in %APPDATA% anyway. Running setup as administrator, or choosing "all users" when asked,
; installs into Program Files instead.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
; Refuse to install/uninstall while the portal is running (matches app_launcher's
; single-instance mutex) so the exe is never replaced mid-session.
AppMutex=HomeCarePortal_SGH_SingleInstance_v2
CloseApplications=yes
VersionInfoVersion={#MyAppVersion}
; User data lives in %APPDATA%\SaudiGermanHospital\HomeCarePortal and is never
; touched by setup or uninstall.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\HomeCarePortal.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
