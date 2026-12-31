#define Surum "1.2.0"

[Setup]
AppId={{6B0E8B1C-6F0B-4E0B-9C1B-54A5B2D0F7C1}
AppName=Toolbox
AppVersion={#Surum}
AppVerName=Toolbox {#Surum}
AppPublisherURL=https://github.com/mchtaktss/toolbox
VersionInfoVersion={#Surum}
DefaultDirName={localappdata}\Programs\Toolbox
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=..\cikti
OutputBaseFilename=Toolbox-Kurulum-{#Surum}
SetupIconFile=..\toolbox.ico
UninstallDisplayIcon={app}\Toolbox.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "masaustu"; Description: "Masaüstüne kısayol koy"
Name: "acilis"; Description: "Bilgisayar açılınca Toolbox da açılsın"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Toolbox\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\UCUNCU-TARAF-LISANSLARI.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Toolbox"; Filename: "{app}\Toolbox.exe"
Name: "{userdesktop}\Toolbox"; Filename: "{app}\Toolbox.exe"; Tasks: masaustu
Name: "{userstartup}\Toolbox"; Filename: "{app}\Toolbox.exe"; Tasks: acilis

[Run]
Filename: "{app}\Toolbox.exe"; Description: "Toolbox'ı aç"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Toolbox.exe"; Parameters: "--kapat"; RunOnceId: "Kapat"; Flags: runhidden

[UninstallDelete]
Type: files; Name: "{userstartup}\Toolbox.lnk"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Kod: Integer;
begin
  { Güncellemede açık olan kopya önce düzgünce kapatılır. }
  if FileExists(ExpandConstant('{app}\Toolbox.exe')) then
    Exec(ExpandConstant('{app}\Toolbox.exe'), '--kapat', '', SW_HIDE, ewWaitUntilTerminated, Kod);
  Result := '';
end;
