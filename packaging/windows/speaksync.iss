; SpeakSync Inno Setup Compiler Script
; Generates a clean, accessible, modern Windows installer for SpeakSync

#define MyAppName "SpeakSync"
#define MyAppVersion "0.2.0"
#define MyAppPublisher "Aarush Bhat"
#define MyAppURL "https://github.com/Aarushb/speak-sync"
#define MyAppExeName "speaksync.exe"
#define MyAppSourceDir "..\..\dist\speaksync"

[Setup]
; App identification
AppId={{E58BAE42-66C7-4A19-94F3-88225CDD2E2B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases

; Modern per-user installation (no admin elevation required)
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes

; Output settings
OutputDir=..\..\dist
OutputBaseFilename=SpeakSync-v{#MyAppVersion}-windows-setup
SetupIconFile=..\..\assets\speaksync.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

; Installation options
ShowLanguageDialog=no
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "&Start SpeakSync when Windows starts"; GroupDescription: "Windows Startup:"; Check: not IsUpgrade

[Files]
Source: "{#MyAppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Versions up to 0.2.0 installed a second, unused copy of the assets folder:
Type: files; Name: "{app}\assets\start.ogg"
Type: files; Name: "{app}\assets\start.flac"
Type: files; Name: "{app}\assets\loopty.ogg"
Type: files; Name: "{app}\assets\loopty.flac"
Type: files; Name: "{app}\assets\finish.ogg"
Type: files; Name: "{app}\assets\finish.flac"
Type: files; Name: "{app}\assets\speaksync.ico"
Type: dirifempty; Name: "{app}\assets"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Interoperable with SpeakSync's in-app autostart toggle:
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SpeakSync"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart
; Also clean up on uninstall when autostart was enabled from within the app:
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "SpeakSync"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
; In-app updates run silently, so restart the app without asking:
Filename: "{app}\{#MyAppExeName}"; Flags: nowait skipifnotsilent; Check: IsUpgrade

[Code]
// Upgrades must leave the user's current autostart setting alone
function IsUpgrade: Boolean;
begin
  Result := WizardForm.PrevAppDir <> '';
end;
