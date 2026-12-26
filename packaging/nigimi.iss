; Установщик Nigimi. Собирается так: iscc /DVersion=1.0 /DFileVersion=1.0.0.0 packaging\nigimi.iss
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef FileVersion
  #define FileVersion "0.0.0.0"
#endif
#define Url "https://github.com/Overlord0077/Nigimi"

[Setup]
AppId={{6E696769-6D69-4E33-8001-4F7665726C64}
AppName=Nigimi
AppVersion={#Version}
AppVerName=Nigimi {#Version}
AppPublisher=Overlord0077
AppPublisherURL={#Url}
AppSupportURL={#Url}/issues
AppUpdatesURL={#Url}/releases
VersionInfoVersion={#FileVersion}
VersionInfoDescription=Nigimi Setup
VersionInfoProductTextVersion={#Version}
DefaultDirName={autopf}\Nigimi
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=Nigimi_Setup
SetupIconFile=..\build\nigimi.ico
UninstallDisplayIcon={app}\Nigimi.exe
UninstallDisplayName=Nigimi
WizardStyle=modern dark
WizardImageFile=..\build\wizard-100.png,..\build\wizard-150.png,..\build\wizard-200.png
WizardSmallImageFile=..\build\small-100.png,..\build\small-150.png,..\build\small-200.png
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
CloseApplications=no
; старые файлы к этому времени уже убраны: отмена посередине оставила бы половину программы
AllowCancelDuringInstall=no
ShowLanguageDialog=auto

[Languages]
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
ru.Autostart=Запускать вместе с Windows (сразу в трее)
en.Autostart=Start with Windows (straight to the tray)
de.Autostart=Mit Windows starten (direkt im Infobereich)
ar.Autostart=التشغيل مع ويندوز (في منطقة الإعلام مباشرة)
ru.Preparing=Последние приготовления...
en.Preparing=Finishing touches...
de.Preparing=Letzte Vorbereitungen...
ar.Preparing=اللمسات الأخيرة...
ru.AskRestore=Вернуть настройки Windows такими, какими они были до Nigimi?%n%nНажми «Нет», если хочешь оставить твики, DNS и план питания.
en.AskRestore=Restore Windows settings to what they were before Nigimi?%n%nChoose No to keep the tweaks, DNS and power plan.
de.AskRestore=Windows-Einstellungen auf den Stand vor Nigimi zurücksetzen?%n%nMit «Nein» bleiben Tweaks, DNS und Energieplan erhalten.
ar.AskRestore=هل تريد إعادة إعدادات ويندوز كما كانت قبل Nigimi؟%n%nاختر «لا» للإبقاء على التعديلات وخوادم DNS وخطة الطاقة.
ru.StillRunning=Nigimi ещё работает. Закрой её через значок в трее и запусти установку снова.
en.StillRunning=Nigimi is still running. Quit it from the tray icon and run the setup again.
de.StillRunning=Nigimi läuft noch. Beende es über das Symbol im Infobereich und starte das Setup erneut.
ar.StillRunning=ما زال Nigimi يعمل. أغلقه من أيقونة منطقة الإعلام ثم أعد تشغيل التثبيت.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
Name: "autostart"; Description: "{cm:Autostart}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Nigimi\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Nigimi"; Filename: "{app}\Nigimi.exe"; AppUserModelID: "Overlord0077.Nigimi"
Name: "{autodesktop}\Nigimi"; Filename: "{app}\Nigimi.exe"; AppUserModelID: "Overlord0077.Nigimi"; Tasks: desktopicon

[Run]
Filename: "{app}\Nigimi.exe"; Parameters: "--after-install --autostart"; StatusMsg: "{cm:Preparing}"; Flags: runhidden; Tasks: autostart
Filename: "{app}\Nigimi.exe"; Parameters: "--after-install"; StatusMsg: "{cm:Preparing}"; Flags: runhidden; Tasks: not autostart
Filename: "{app}\Nigimi.exe"; Description: "{cm:LaunchProgram,Nigimi}"; Flags: nowait postinstall skipifsilent runascurrentuser
; обновление кнопкой из самой программы: после установки она открывается снова
Filename: "{app}\Nigimi.exe"; Parameters: "--updated"; Flags: nowait runascurrentuser; Check: Relaunch

; папку, которая была до установки, Inno сам не убирает
[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
const
  Installed = 'Software\Microsoft\Windows\CurrentVersion\Uninstall';
  Ours = '{6E696769-6D69-4E33-8001-4F7665726C64}_is1';

function Relaunch(): Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;

{ Закрывает программы, чей путь подходит под маску, кроме самих установщиков. False, если что-то ещё работает. }
function Stop(Mask: String): Boolean;
var
  Code: Integer;
begin
  Result := True;
  StringChangeEx(Mask, '''', '''''', True);
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -NonInteractive -Command "function Found { Get-Process | Where-Object { $_.Path -like ''' + Mask +
    ''' -and $_.Name -notlike ''*setup*'' } }; Found | Stop-Process -Force -ErrorAction SilentlyContinue; ' +
    'foreach ($turn in 1..40) { if (-not (Found)) { exit 0 }; Start-Sleep -Milliseconds 250 }; exit 1"',
    '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Result := Code = 0;
end;

{ Старые версии ставились в разные папки. Каждую убирает её же удаление, иначе программ станет две. }
procedure RemoveOldVersions(Root: Integer);
var
  Names: TArrayOfString;
  Title, Uninstaller: String;
  I, Turn, Code: Integer;
begin
  if not RegGetSubkeyNames(Root, Installed, Names) then
    exit;
  for I := 0 to GetArrayLength(Names) - 1 do
  begin
    if (CompareText(Names[I], Ours) = 0) or (Pos('_is1', Names[I]) = 0) then
      continue;
    Title := '';
    RegQueryStringValue(Root, Installed + '\' + Names[I], 'DisplayName', Title);
    if (Pos('nigimi', Lowercase(Names[I])) <> 1) and (Pos('nigimi', Lowercase(Title)) <> 1) then
      continue;
    if not RegQueryStringValue(Root, Installed + '\' + Names[I], 'UninstallString', Uninstaller) then
      continue;
    Uninstaller := RemoveQuotes(Uninstaller);
    if not FileExists(Uninstaller) then
      continue;
    Log('Старая версия: ' + Title + ', ' + Uninstaller);
    Stop(ExtractFilePath(Uninstaller) + 'Nigimi*.exe');
    Exec(Uninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code);
    { себя удаление стирает последним, уже после выхода: в общей папке оно задело бы новые файлы }
    for Turn := 1 to 50 do
      if FileExists(Uninstaller) then
        Sleep(200);
  end;
end;

{ Стоит ли в папке целая нынешняя версия. У самых старых сборок нет папки app, у повреждённой в ней нет Python. }
function Working(): Boolean;
var
  Found: TFindRec;
begin
  Result := False;
  if not FileExists(ExpandConstant('{app}\Nigimi.exe')) then
    exit;
  if FindFirst(ExpandConstant('{app}\app\python3*.dll'), Found) then
  begin
    repeat
      if CompareText(Found.Name, 'python3.dll') <> 0 then
        Result := True;
    until not FindNext(Found);
    FindClose(Found);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  { Свою версию сначала просим: она сама вернёт то, что меняла на время игры.
    Старый или сломанный файл с тем же именем не запускаем: он только покажет ошибку. }
  if Working() then
    Exec(ExpandConstant('{app}\Nigimi.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  RemoveOldVersions(HKLM64);
  RemoveOldVersions(HKLM32);
  if DirExists(ExpandConstant('{app}')) and not Stop(ExpandConstant('{app}\*')) then
    Result := CustomMessage('StillRunning');
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
  Restore: Boolean;
begin
  if Step <> usUninstall then
    exit;
  Restore := UninstallSilent() or (MsgBox(CustomMessage('AskRestore'), mbConfirmation, MB_YESNO) = IDYES);
  if Restore then
    Exec(ExpandConstant('{app}\Nigimi.exe'), '--uninstall --restore', '', SW_HIDE, ewWaitUntilTerminated, Code)
  else
    Exec(ExpandConstant('{app}\Nigimi.exe'), '--uninstall', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Restore and (Code = 0) then
  begin
    DelTree(ExpandConstant('{localappdata}\Nigimi'), True, True, True);
    DelTree(ExpandConstant('{commonappdata}\Nigimi'), True, True, True);
  end;
end;
