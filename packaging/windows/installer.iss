; Inno Setup-skript for XLENT scanner light.
; Installerer per bruker (ingen administratorrettigheter) under %LOCALAPPDATA%\Programs.
; Bygg: ISCC.exe /DAppVersion=0.4.0 packaging\windows\installer.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F3D2A41-5C7B-4E8A-9B1D-3A2F7C9E4B10}
AppName=XLENT scanner light
AppVersion={#AppVersion}
AppPublisher=XLENT
DefaultDirName={localappdata}\Programs\XLENT scanner light
DefaultGroupName=XLENT scanner light
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist\installer
OutputBaseFilename=XLENT-scanner-light-{#AppVersion}-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=xlent_scanner_light.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=XLENT scanner light
UninstallDisplayIcon={app}\XLENT scanner light.exe

[Languages]
Name: "norwegian"; MessagesFile: "compiler:Languages\Norwegian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\..\dist\XLENT scanner light\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\XLENT scanner light"; Filename: "{app}\XLENT scanner light.exe"
Name: "{autodesktop}\XLENT scanner light"; Filename: "{app}\XLENT scanner light.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\XLENT scanner light.exe"; Description: "{cm:LaunchProgram,XLENT scanner light}"; Flags: nowait postinstall skipifsilent
