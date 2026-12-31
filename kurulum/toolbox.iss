#define Surum "1.4.2"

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
; Dil penceresi bilgisayarın dili seçili gelir.
ShowLanguageDialog=yes
UsePreviousLanguage=no

[Languages]
; Listede olmayan bir bilgisayar dilinde ilk sıradaki (İngilizce) kullanılır.
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
en.Masaustu=Put a shortcut on the desktop
tr.Masaustu=Masaüstüne kısayol koy
de.Masaustu=Verknüpfung auf den Desktop legen
fr.Masaustu=Placer un raccourci sur le bureau
es.Masaustu=Poner un acceso directo en el escritorio
ru.Masaustu=Создать ярлык на рабочем столе
en.Acilis=Start Toolbox with the computer
tr.Acilis=Bilgisayar açılınca Toolbox da açılsın
de.Acilis=Toolbox mit dem Computer starten
fr.Acilis=Lancer Toolbox au démarrage
es.Acilis=Iniciar Toolbox con el equipo
ru.Acilis=Запускать Toolbox вместе с компьютером
en.Ac=Open Toolbox
tr.Ac=Toolbox'ı aç
de.Ac=Toolbox öffnen
fr.Ac=Ouvrir Toolbox
es.Ac=Abrir Toolbox
ru.Ac=Открыть Toolbox

en.AdaBaslik=Would you like Ada?
en.AdaNedir=Ada is a glass notch at the top of the screen, a dock and desktop cards.
en.AdaNot=You can change this later with one button in Toolbox. Going back to the original taskbar is one click.
en.AdaYok=No, install only Toolbox
en.AdaVar=Yes, with Ada (the Windows taskbar stays)
en.AdaHepsi=Yes, and let Ada replace the taskbar
tr.AdaBaslik=Ada'yı da kurayım mı?
tr.AdaNedir=Ada; ekranın üstünde cam çentik, altta uygulama çubuğu ve masaüstü kartlarıdır.
tr.AdaNot=Sonradan Toolbox'tan tek düğmeyle açıp kapatabilirsin. Orijinal başlat çubuğuna dönmek de tek tık.
tr.AdaYok=Hayır, yalnız Toolbox kurulsun
tr.AdaVar=Evet, Ada da gelsin (başlat çubuğu orijinal kalsın)
tr.AdaHepsi=Evet, başlat çubuğunun yerine de Ada geçsin
de.AdaBaslik=Möchtest du auch Ada?
de.AdaNedir=Ada ist eine Glas-Notch oben am Bildschirm, ein Dock und Desktop-Karten.
de.AdaNot=Das lässt sich später mit einer Taste in Toolbox ändern. Zurück zur originalen Taskleiste geht mit einem Klick.
de.AdaYok=Nein, nur Toolbox installieren
de.AdaVar=Ja, mit Ada (die Windows-Taskleiste bleibt)
de.AdaHepsi=Ja, und Ada ersetzt die Taskleiste
fr.AdaBaslik=Voulez-vous aussi Ada ?
fr.AdaNedir=Ada est une encoche en verre en haut de l'écran, un dock et des cartes sur le bureau.
fr.AdaNot=Modifiable plus tard d'un seul bouton dans Toolbox. Un clic suffit pour retrouver la barre d'origine.
fr.AdaYok=Non, installer seulement Toolbox
fr.AdaVar=Oui, avec Ada (la barre des tâches Windows reste)
fr.AdaHepsi=Oui, et Ada remplace la barre des tâches
es.AdaBaslik=¿Quieres también Ada?
es.AdaNedir=Ada es una muesca de cristal en la parte superior, un dock y tarjetas en el escritorio.
es.AdaNot=Puedes cambiarlo después con un botón en Toolbox. Volver a la barra original es un clic.
es.AdaYok=No, instalar solo Toolbox
es.AdaVar=Sí, con Ada (la barra de Windows se queda)
es.AdaHepsi=Sí, y que Ada sustituya la barra de tareas
ru.AdaBaslik=Установить также Ada?
ru.AdaNedir=Ada — это стеклянный вырез вверху экрана, док и карточки на рабочем столе.
ru.AdaNot=Позже это меняется одной кнопкой в Toolbox. Вернуть обычную панель задач можно одним щелчком.
ru.AdaYok=Нет, только Toolbox
ru.AdaVar=Да, вместе с Ada (панель задач Windows остаётся)
ru.AdaHepsi=Да, и пусть Ada заменит панель задач

[Tasks]
Name: "masaustu"; Description: "{cm:Masaustu}"
Name: "acilis"; Description: "{cm:Acilis}"; Flags: unchecked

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
Filename: "{app}\Toolbox.exe"; Description: "{cm:Ac}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Toolbox.exe"; Parameters: "--kapat"; RunOnceId: "Kapat"; Flags: runhidden

[UninstallDelete]
Type: files; Name: "{userstartup}\Toolbox.lnk"

[Code]
var
  AdaSayfa: TInputOptionWizardPage;

function AdaDurum: Integer;
var
  Ham: AnsiString;
  Yer: Integer;
begin
  { Güncellemede kullanıcının şimdiki seçimi, ilk kurulumda Ada seçili gelir. }
  Result := 1;
  if not LoadStringFromFile(ExpandConstant('{userappdata}\Toolbox\ada.json'), Ham) then
    Exit;
  Yer := Pos('"acik":', Ham);
  if Yer = 0 then
    Exit;
  if Copy(Ham, Yer + 8, 4) <> 'true' then
    Result := 0
  else if Pos('"baslat": true', Ham) > 0 then
    Result := 2;
end;

procedure InitializeWizard;
begin
  AdaSayfa := CreateInputOptionPage(wpWelcome, CustomMessage('AdaBaslik'), CustomMessage('AdaNedir'), CustomMessage('AdaNot'), True, False);
  AdaSayfa.Add(CustomMessage('AdaYok'));
  AdaSayfa.Add(CustomMessage('AdaVar'));
  AdaSayfa.Add(CustomMessage('AdaHepsi'));
  AdaSayfa.SelectedValueIndex := AdaDurum;
end;

{ Sessiz kurulumda soru sorulmaz: yalnız /ADA=yok, ada ya da hepsi verilirse yazılır. }
procedure AdaYaz;
var
  Secim: String;
begin
  Secim := ExpandConstant('{param:ADA|}');
  if (Secim = '') and not WizardSilent then
    case AdaSayfa.SelectedValueIndex of
      0: Secim := 'yok';
      1: Secim := 'ada';
      2: Secim := 'hepsi';
    end;
  if Secim = '' then
    Exit;
  ForceDirectories(ExpandConstant('{userappdata}\Toolbox'));
  SaveStringToFile(ExpandConstant('{userappdata}\Toolbox\ada-secim.txt'), Secim, False);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Kod: Integer;
begin
  { Güncellemede açık olan kopya önce düzgünce kapatılır. }
  if FileExists(ExpandConstant('{app}\Toolbox.exe')) then
    Exec(ExpandConstant('{app}\Toolbox.exe'), '--kapat', '', SW_HIDE, ewWaitUntilTerminated, Kod);
  Result := '';
end;

function PcDili: String;
begin
  case GetUILanguage and $3FF of
    $1F: Result := 'tr';
    $07: Result := 'de';
    $0C: Result := 'fr';
    $0A: Result := 'es';
    $19: Result := 'ru';
  else
    Result := 'en';
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Klasor: String;
begin
  { Bilgisayarın dili seçiliyse dosya yazılmaz: Toolbox zaten ona uyar ve
    kullanıcının ayarlardan yaptığı seçim güncellemede bozulmaz. }
  if CurStep = ssPostInstall then
    AdaYaz;
  if (CurStep = ssPostInstall) and (ActiveLanguage <> PcDili) then
  begin
    Klasor := ExpandConstant('{userappdata}\Toolbox');
    ForceDirectories(Klasor);
    SaveStringToFile(Klasor + '\dil.txt', ActiveLanguage, False);
  end;
end;
