; Inno Setup-skript for Redaction Scanner (het XLENT scanner light til og med 0.6.0).
; Installerer per bruker (ingen administratorrettigheter) under %LOCALAPPDATA%\Programs.
; Bygg: ISCC.exe /DAppVersion=0.9.0 packaging\windows\installer.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

; Navnet på programmet er likt på alle språk (APP_NAME i xlent_scanner_light/__init__.py).
#define AppName "Redaction Scanner"
#define OldName "XLENT scanner light"

[Setup]
; Samme AppId som før navnebyttet, så en ny versjon erstatter den gamle i stedet for å legge seg ved siden av.
; Mappen fra første installasjon brukes videre; startmenyen får det nye navnet.
AppId={{6F3D2A41-5C7B-4E8A-9B1D-3A2F7C9E4B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=XLENT
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UsePreviousGroup=no
PrivilegesRequired=lowest
OutputDir=..\..\dist\installer
OutputBaseFilename=Redaction-Scanner-{#AppVersion}-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=xlent_scanner_light.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppName}.exe
ChangesAssociations=yes

[Languages]
Name: "norwegian"; MessagesFile: "compiler:Languages\Norwegian.isl"
; Norsk, svensk, dansk eller engelsk etter språket i Windows. Svensk følger ikke med alle versjoner av Inno Setup.
#if FileExists(CompilerPath + "Languages\Swedish.isl")
  #define HasSwedish
Name: "swedish"; MessagesFile: "compiler:Languages\Swedish.isl"
#endif
Name: "danish"; MessagesFile: "compiler:Languages\Danish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
; Programmet retter menyteksten selv når brukeren velger et annet språk (desktop.py).
ScanWith=Scan with {#AppName}
ExplorerGroup=Windows Explorer:
ExplorerMenu=Show “Scan with {#AppName}” when you right-click documents and folders
norwegian.ScanWith=Skann med {#AppName}
norwegian.ExplorerGroup=Windows Utforsker:
norwegian.ExplorerMenu=Vis «Skann med {#AppName}» når du høyreklikker på dokumenter og mapper
danish.ScanWith=Scan med {#AppName}
danish.ExplorerGroup=Windows Stifinder:
danish.ExplorerMenu=Vis ”Scan med {#AppName}”, når du højreklikker på dokumenter og mapper
#ifdef HasSwedish
swedish.ScanWith=Skanna med {#AppName}
swedish.ExplorerGroup=Utforskaren i Windows:
swedish.ExplorerMenu=Visa ”Skanna med {#AppName}” när du högerklickar på dokument och mappar
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "contextmenu"; Description: "{cm:ExplorerMenu}"; GroupDescription: "{cm:ExplorerGroup}"

[InstallDelete]
; Rester etter det gamle navnet.
Type: files; Name: "{app}\{#OldName}.exe"
Type: files; Name: "{userprograms}\{#OldName}\{#OldName}.lnk"
Type: dirifempty; Name: "{userprograms}\{#OldName}"
Type: files; Name: "{userdesktop}\{#OldName}.lnk"

[Files]
Source: "..\..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

; Høyreklikk i Utforsker, bare for denne brukeren. Filtypene er de samme som i extract.py, pluss ZIP
; (tests/test_installer.py passer på det). «%1» er stien til filen eller mappen.
#define Exe "{app}\" + AppName + ".exe"
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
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
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}"; ValueType: string; ValueData: "{cm:ScanWith}"; Tasks: contextmenu
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}"; ValueType: string; ValueName: "Icon"; ValueData: """{#Exe}"""; Tasks: contextmenu
Root: HKCU; Subkey: "{#Classes}{#Kinds[I]}{#Verb}\command"; ValueType: string; ValueData: """{#Exe}"" ""%1"""; Tasks: contextmenu
#endsub
#for {I = 0; I < 10; I++} MenuEntry
; Programmet setter denne selv når brukeren velger «Start med Windows»; her ryddes den bare bort.
Root: HKCU; Subkey: "{#RunKey}"; ValueType: none; ValueName: "{#AppName}"; Flags: dontcreatekey uninsdeletevalue
; Programmet holder seg selv utenfor feilrapportering til Microsoft (privacy.py). Ryddes ved avinstallering.
Root: HKCU; Subkey: "Software\Microsoft\Windows\Windows Error Reporting\ExcludedApplications"; ValueType: none; ValueName: "{#AppName}.exe"; Flags: dontcreatekey uninsdeletevalue

[Code]
// Programmet kan ligge skjult ved klokken med mappevakten på. Be det avslutte før filene byttes ut
// eller fjernes. kjorer.json finnes bare mens en versjon som forstår --avslutt, kjører.
procedure QuitApp(Name: String);
var
  Code: Integer;
  Exe: String;
begin
  Exe := ExpandConstant('{app}\') + Name + '.exe';
  if FileExists(ExpandConstant('{userappdata}\xlent-scanner-light\kjorer.json')) and FileExists(Exe) then
  begin
    Exec(Exe, '--avslutt', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(1000); // Windows slipper programfilene et øyeblikk etter at prosessen er borte
  end;
end;

procedure QuitRunningApp;
begin
  QuitApp('{#AppName}');
  QuitApp('{#OldName}');
end;

// Den som hadde slått på «Start med Windows» under det gamle navnet, beholder valget under det nye.
procedure CurStepChanged(CurStep: TSetupStep);
var
  Command: String;
begin
  if (CurStep = ssPostInstall) and RegQueryStringValue(HKCU, '{#RunKey}', '{#OldName}', Command) then
  begin
    RegWriteStringValue(HKCU, '{#RunKey}', '{#AppName}', ExpandConstant('"{app}\{#AppName}.exe" --minimert'));
    RegDeleteValue(HKCU, '{#RunKey}', '{#OldName}');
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
Filename: "{app}\{#AppName}.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
