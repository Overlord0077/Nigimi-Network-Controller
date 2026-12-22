; Установщик Nigimi. Собирается так: iscc /DVersion=3.0.0 /DFileVersion=3.0.0.0 packaging\nigimi.iss
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef FileVersion
  #define FileVersion "0.0.0.0"
#endif
#define Url "https://github.com/Overlord0077/Nigimi-Network-Controller"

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

[Files]
Source: "..\dist\Nigimi\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Nigimi"; Filename: "{app}\Nigimi.exe"; AppUserModelID: "Overlord0077.Nigimi"
Name: "{autodesktop}\Nigimi"; Filename: "{app}\Nigimi.exe"; AppUserModelID: "Overlord0077.Nigimi"; Tasks: desktopicon

[Run]
Filename: "{app}\Nigimi.exe"; Parameters: "--after-install --autostart"; StatusMsg: "{cm:Preparing}"; Flags: runhidden; Tasks: autostart
Filename: "{app}\Nigimi.exe"; Parameters: "--after-install"; StatusMsg: "{cm:Preparing}"; Flags: runhidden; Tasks: not autostart
Filename: "{app}\Nigimi.exe"; Description: "{cm:LaunchProgram,Nigimi}"; Flags: nowait postinstall skipifsilent runascurrentuser

[Code]
const
  OldKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Nigimi_is1';

{ Версия 2.0 ставилась отдельно и как 32-битная. Убираем её, чтобы не было двух программ. }
procedure RemoveOldVersion();
var
  Command, Folder: String;
  Code: Integer;
begin
  if not RegQueryStringValue(HKLM32, OldKey, 'UninstallString', Command) then
    exit;
  Command := RemoveQuotes(Command);
  if RegQueryStringValue(HKLM32, OldKey, 'InstallLocation', Folder) then
    Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -NonInteractive -Command "Get-Process | Where-Object { $_.Path -like ''' + RemoveBackslash(Folder) +
      '\*'' } | Stop-Process -Force"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if FileExists(Command) then
    Exec(Command, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\Nigimi.exe')) then
    if Exec(ExpandConstant('{app}\Nigimi.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code <> 0) then
      Result := CustomMessage('StillRunning');
  if Result = '' then
    RemoveOldVersion();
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
