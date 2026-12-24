#define AppVersion GetEnv("APPLYPILOT_VERSION")
#if AppVersion == ""
  #error "APPLYPILOT_VERSION must be set from pyproject.toml by the build script."
#endif

[Setup]
AppId={{69A1D9BD-739D-477F-A7DE-AB7000472EEF}
AppName=ApplyPilot
AppVersion={#AppVersion}
AppPublisher=ApplyPilot
DefaultDirName={localappdata}\Programs\ApplyPilot
DefaultGroupName=ApplyPilot
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\dist
OutputBaseFilename=ApplyPilot-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes

[Files]
Source: "..\dist\ApplyPilot\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs
Source: "..\build\dependencies\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\ApplyPilot"; Filename: "{app}\ApplyPilot.exe"
Name: "{autodesktop}\ApplyPilot"; Filename: "{app}\ApplyPilot.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime..."; Flags: waituntilterminated runhidden; Check: not IsWebView2Installed
Filename: "{app}\ApplyPilot.exe"; Description: "Launch ApplyPilot"; Flags: nowait postinstall skipifsilent

[Code]
function IsWebView2Installed(): Boolean;
var
  Version: string;
  RuntimeKey: string;
begin
  RuntimeKey :=
    'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result :=
    (RegQueryStringValue(HKLM32, RuntimeKey, 'pv', Version) and
      (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, RuntimeKey, 'pv', Version) and
      (Version <> '') and (Version <> '0.0.0.0'));
end;
