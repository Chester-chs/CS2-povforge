; Inno Setup script for the PovForge installer (https://jrsoftware.org/isinfo.php).
; Built by .github/workflows/windows-app.yml:
;   iscc /DAppVersion=<version> packaging\povforge.iss
; Installs for the current user only (no admin rights), adds a desktop icon and
; a Start menu entry, and registers an uninstaller.

#ifndef AppVersion
  #error Pass /DAppVersion from povforge/__init__.py
#endif

[Setup]
AppId={{6E0B5A4C-2F1E-4C7B-9C64-6A1D2C9F7B11}
AppName=PovForge
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
AppVerName=PovForge {#AppVersion}
AppPublisher=PovForge (personal, non-commercial)
AppPublisherURL=https://github.com/Chester-chs/CS2-povforge
AppSupportURL=https://github.com/Chester-chs/CS2-povforge/issues
AppUpdatesURL=https://github.com/Chester-chs/CS2-povforge/releases/latest
DefaultDirName={localappdata}\Programs\PovForge
DefaultGroupName=PovForge
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
; Older installs recorded a recursive delete of {app}. Do not carry it forward.
; Rebuild the log from the files in this installation only.
UninstallLogMode=overwrite
OutputDir=dist
OutputBaseFilename=PovForge-Setup
SetupIconFile=..\povforge\gui\static\povforge.ico
UninstallDisplayIcon={app}\PovForge.exe
UninstallDisplayName=PovForge
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"; InfoBeforeFile: "privacy.zh-CN.txt"
Name: "english"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "privacy.en.txt"

[CustomMessages]
chinesesimplified.LaunchApp=打开 PovForge
english.LaunchApp=Open PovForge
chinesesimplified.DesktopIcon=在桌面上创建 PovForge 图标
english.DesktopIcon=Put a PovForge icon on the desktop

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"

[Files]
Source: "privacy.zh-CN.txt"; DestDir: "{app}"; DestName: "PovForge-privacy-v2.txt"; Languages: chinesesimplified; Flags: ignoreversion
Source: "privacy.en.txt"; DestDir: "{app}"; DestName: "PovForge-privacy-v2.txt"; Languages: english; Flags: ignoreversion
Source: "dist\PovForge\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\PovForge"; Filename: "{app}\PovForge.exe"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\povforge\gui\static\brand\povforge.ico"; AppUserModelID: "ChesterChs.PovForge"; Tasks: desktopicon
Name: "{autoprograms}\PovForge"; Filename: "{app}\PovForge.exe"; WorkingDir: "{app}"; IconFilename: "{app}\_internal\povforge\gui\static\brand\povforge.ico"; AppUserModelID: "ChesterChs.PovForge"

[Run]
Filename: "{app}\PovForge.exe"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent
; in-app update: the app runs this installer with /SILENT /update=1 and quits;
; open the new version when the install is done
Filename: "{app}\PovForge.exe"; Flags: nowait; Check: IsAppUpdate

[Code]
function IsAppUpdate: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;
