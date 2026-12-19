; VANTA, per-user install. No administrator prompt and no data in {app}.
;
; Build it with scripts/build_installer.py after scripts/build_exe.py and
; scripts/package_release.py. The generated include carries the version.
#include "..\build\installer_version.iss"

[Setup]
AppId={{5E7B2F0C-3A4D-4E6B-9C1D-7A8E2F3B4C5D}
AppName=VANTA
AppVersion={#MyAppVersion}
AppVerName=VANTA {#MyAppVersion}
AppPublisher=ezur
AppPublisherURL=https://github.com/ezurinho/vanta
AppSupportURL=https://github.com/ezurinho/vanta
AppUpdatesURL=https://github.com/ezurinho/vanta/releases
DefaultDirName={localappdata}\Programs\VANTA
DefaultGroupName=VANTA
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=VANTA-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\VANTA.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=VANTA.exe,VANTA-Launcher.exe
RestartApplications=no
VersionInfoVersion={#MyAppVersion4}
VersionInfoCompany=ezur
VersionInfoDescription=VANTA installer
VersionInfoProductName=VANTA
VersionInfoProductVersion={#MyAppVersion}

[Languages]
; English only: every wizard page, button and message ships in English.
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; A 0.5.0 copy carried this program file; the new build lists its hashes in
; the release instead, so the stale file must not stay in {app}.
Type: files; Name: "{app}\SHA256SUMS.txt"

[Files]
Source: "..\dist\VANTA.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\VANTA-Launcher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\launcher\VANTA-Launcher.exe"; DestDir: "{app}\launcher"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\VANTA"; Filename: "{app}\VANTA-Launcher.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\VANTA"; Filename: "{app}\VANTA-Launcher.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\VANTA-Launcher.exe"; Description: "{cm:LaunchProgram,VANTA}"; Flags: nowait postinstall skipifsilent

; The data folder (%LOCALAPPDATA%\Vanta) and its playstyles are outside {app}.
; No [UninstallDelete] entry points at it, so an upgrade and even an uninstall
; leave the user's settings, learning and playstyles in place.
