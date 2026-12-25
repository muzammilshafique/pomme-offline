; Installs a release bundle (the files of pomme-client-windows-x64.zip) for the
; current user, into a folder the client's updater can write to.
;
; usage: iscc /DAppVersion=<x.y.z> /DBundle=<bundle-dir> /DOutDir=<out-dir> /DOutName=<name> pomme.iss

[Setup]
AppId={{7B4E62D1-3F9A-4D8E-9C12-8A45B7E91F03}
AppName=Pomme Offline
AppVersion={#AppVersion}
AppPublisher=Pomme Offline (Downstream of PommeMC)
AppPublisherURL=https://github.com/muzammilshafique/pomme-offline
DefaultDirName={localappdata}\Programs\PommeOffline
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutDir}
OutputBaseFilename={#OutName}
SetupIconFile=..\..\pomme-client\assets\icon.ico
UninstallDisplayIcon={app}\pomme-client.exe
; The uninstaller's own name is fixed (unins000), so it gets its own folder.
UninstallFilesDir={app}\uninstall
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

; Installs from before UninstallFilesDir kept the uninstaller beside the game.
[InstallDelete]
Type: files; Name: "{app}\unins*.exe"
Type: files; Name: "{app}\unins*.dat"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion
; OpenAL Soft's licence and notice, out of the game's folder.
Source: "..\..\pomme-client\third-party\OpenAL-Soft-*.txt"; DestDir: "{app}\uninstall"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}\uninstall"; Flags: ignoreversion
Source: "..\..\LICENSE-AGPL-3.0"; DestDir: "{app}\uninstall"; Flags: ignoreversion
Source: "..\..\THIRD_PARTY_LICENSES.md"; DestDir: "{app}\uninstall"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Pomme Offline"; Filename: "{app}\pomme-client.exe"
Name: "{autodesktop}\Pomme Offline"; Filename: "{app}\pomme-client.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\pomme-client.exe"; Description: "{cm:LaunchProgram,Pomme Offline}"; Flags: nowait postinstall skipifsilent

; What the updater, the unpacked natives and releases from before OpenAL was
; embedded leave behind; the rest of the data folder (%LOCALAPPDATA%\Pomme)
; stays.
[UninstallDelete]
Type: files; Name: "{app}\*.old"
Type: files; Name: "{app}\OpenAL*"
Type: filesandordirs; Name: "{app}\.pomme-update"
Type: filesandordirs; Name: "{localappdata}\Pomme\natives"
