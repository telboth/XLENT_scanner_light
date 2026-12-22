; Inno Setup-skript for XLENT scanner light.
; Installerer per bruker (ingen administratorrettigheter) under %LOCALAPPDATA%\Programs.
; Bygg: ISCC.exe /DAppVersion=0.6.0 packaging\windows\installer.iss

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
ChangesAssociations=yes

[Languages]
Name: "norwegian"; MessagesFile: "compiler:Languages\Norwegian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "contextmenu"; Description: "Vis «Skann med XLENT» når du høyreklikker på dokumenter og mapper"; GroupDescription: "Windows Utforsker:"

[Files]
Source: "..\..\dist\XLENT scanner light\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\XLENT scanner light"; Filename: "{app}\XLENT scanner light.exe"
Name: "{autodesktop}\XLENT scanner light"; Filename: "{app}\XLENT scanner light.exe"; Tasks: desktopicon

; Høyreklikk i Utforsker, bare for denne brukeren. Filtypene er de samme som i extract.py, pluss ZIP
; (tests/test_installer.py passer på det). «%1» er stien til filen eller mappen.
#define Exe "{app}\XLENT scanner light.exe"
#define Classes "Software\Classes\"
#define Verb "\shell\XlentScannerLight"
#dim Kinds[10]
#define Kinds[0] "SystemFileAssociations\.docx"
#define Kinds[1] "SystemFileAssociations\.xlsx"
#define Kinds[2] "SystemFileAssociations\.pptx"
#define Kinds[3] "SystemFileAssociations\.pdf"
#define Kinds[4] "SystemFileAssociations\.eml"
#define Kinds[5] "SystemFileAssociations\.txt"
#define Kinds[6] "SystemFileAssociations\.md"
#define Kinds[7] "SystemFileAssociations\.csv"
#define Kinds[8] "SystemFileAssociations\.zip"
#define Kinds[9] "Directory"
#define I

[Registry]
#sub MenuEntry
; Fjernes først, slik at menyvalget forsvinner når noen installerer på nytt uten det.
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}"; ValueType: none; Flags: deletekey dontcreatekey uninsdeletekey
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}"; ValueType: string; ValueData: "Skann med XLENT"; Tasks: contextmenu
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}"; ValueType: string; ValueName: "Icon"; ValueData: """{#Exe}"""; Tasks: contextmenu
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}\command"; ValueType: string; ValueData: """{#Exe}"" ""%1"""; Tasks: contextmenu
#endsub
#for {I = 0; I < 10; I++} MenuEntry
; Programmet setter denne selv når brukeren velger «Start med Windows»; her ryddes den bare bort.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "XLENT scanner light"; Flags: dontcreatekey uninsdeletevalue

[Code]
// Programmet kan ligge skjult ved klokken med mappevakten på. Be det avslutte før filene byttes ut
// eller fjernes. kjorer.json finnes bare mens en versjon som forstår --avslutt, kjører.
procedure QuitRunningApp;
var
  Code: Integer;
  Exe: String;
begin
  Exe := ExpandConstant('{app}\XLENT scanner light.exe');
  if FileExists(ExpandConstant('{userappdata}\xlent-scanner-light\kjorer.json')) and FileExists(Exe) then
  begin
    Exec(Exe, '--avslutt', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(1000); // Windows slipper programfilene et øyeblikk etter at prosessen er borte
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  QuitRunningApp;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    QuitRunningApp;
end;

[Run]
Filename: "{app}\XLENT scanner light.exe"; Description: "{cm:LaunchProgram,XLENT scanner light}"; Flags: nowait postinstall skipifsilent
