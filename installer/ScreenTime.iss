#define MyAppName "Экранное время"
#define MyAppEnName "Screen Time"
#ifndef MyAppVersion
#define MyAppVersion "4.4.0"
#endif
#define MyAppPublisher "Screen Time"
#ifndef MyDistDir
#define MyDistDir "..\dist\ScreenTime"
#endif
#define MyAppExeName "ScreenTime.exe"

[Setup]
AppId={{8E9F4A1C-4B27-4E81-A9D3-2F6C5D18E204}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Screen Time
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
DisableProgramGroupPage=no
LicenseFile=EULA_ru.txt
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
#ifndef MyOutputBaseFilename
#define MyOutputBaseFilename "ScreenTime_Setup_v4.4.0"
#endif
OutputBaseFilename={#MyOutputBaseFilename}
SetupIconFile=..\app\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} ({#MyAppEnName})
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
AppMutex=ScreenTimeSingleInstanceMutex
CloseApplications=force

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать значок на рабочем столе"; GroupDescription: "Ярлыки и отображение:"
Name: "startmenuicon"; Description: "Создать значок в меню «Пуск»"; GroupDescription: "Ярлыки и отображение:"
Name: "autostart"; Description: "Запускать автоматически вместе с Windows (в трее)"; GroupDescription: "Дополнительно:"

[Files]
Source: "{#MyDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
Name: "{group}\Удалить {#MyAppName}"; Filename: "{uninstallexe}"; Tasks: startmenuicon
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "schtasks.exe"; Parameters: "/Create /TN ""ScreenTimeTracker"" /TR ""\""{app}\{#MyAppExeName}\"" --minimized"" /SC ONLOGON /RL HIGHEST /F"; Flags: runhidden; Tasks: autostart
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить «{#MyAppName}» сейчас"; Flags: nowait postinstall

[UninstallRun]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--cleanup-blocks"; Flags: runhidden; RunOnceId: "CleanupBlocks"
Filename: "taskkill.exe"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "KillScreenTime"
