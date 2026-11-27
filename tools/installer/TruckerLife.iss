; ATS Trucker Life - Windows installer (0.74.2). Built by build_installer.py, which passes:
;   /DAppVersion=<build>  /DChannel=test|stable  /DNas=<test channel folder>  /DStage=<staged files>
; Per-user install (no admin): %LOCALAPPDATA%\Programs\ATS Trucker Life\{runtime, app, backups}. The app runs from
; source with its own Python (runtime\), exactly like the dev / a test PC - so its updater works the same way.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Channel
  #define Channel "stable"
#endif
#ifndef Nas
  #define Nas ""
#endif

[Setup]
AppId={{5157A0B2-CAB6-4E11-90A5-912422BA734A}
AppName=ATS Trucker Life
AppVersion={#AppVersion}
AppVerName=ATS Trucker Life {#AppVersion}
AppPublisher=ATS Trucker Life
DefaultDirName={localappdata}\Programs\ATS Trucker Life
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=TruckerLife_Setup_{#AppVersion}
SetupIconFile=..\..\companion\assets\icon.ico
UninstallDisplayIcon={app}\app\companion\assets\icon.ico
UninstallDisplayName=ATS Trucker Life
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "{#Stage}\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\app.zip"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "{#Stage}\TruckerLifeCore.dll"; DestDir: "{tmp}"; Flags: deleteafterinstall skipifsourcedoesntexist
Source: "{#Stage}\MicrosoftEdgeWebView2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedWebView2

[Icons]
Name: "{autoprograms}\ATS Trucker Life"; Filename: "{app}\runtime\TruckerLife.exe"; Parameters: "-m companion.ade desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\runtime\TruckerLife.exe"
Name: "{autodesktop}\ATS Trucker Life"; Filename: "{app}\runtime\TruckerLife.exe"; Parameters: "-m companion.ade desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\runtime\TruckerLife.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebView2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime (the app's window)..."; Check: NeedWebView2; Flags: waituntilterminated
Filename: "{app}\runtime\python.exe"; Parameters: "-c ""import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])"" ""{tmp}\app.zip"" ""{app}"""; StatusMsg: "Unpacking the app..."; Flags: runhidden waituntilterminated
Filename: "{app}\runtime\python.exe"; Parameters: "-m companion.install_setup install --dir ""{app}"" --channel {#Channel} --nas ""{#Nas}"" --probe ""{tmp}\TruckerLifeCore.dll"""; WorkingDir: "{app}\app"; StatusMsg: "Checking for a newer build and installing the game plugin..."; Flags: runhidden waituntilterminated
Filename: "{app}\runtime\TruckerLife.exe"; Parameters: "-m companion.ade desktop"; WorkingDir: "{app}\app"; Description: "Start ATS Trucker Life"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\backups"
Type: files; Name: "{app}\install.log"
Type: files; Name: "{app}\install.json"

[Code]
const
  WV2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2(Root: Integer; Key: String): Boolean;
var
  pv: String;
begin
  Result := RegQueryStringValue(Root, Key + WV2, 'pv', pv) and (pv <> '') and (pv <> '0.0.0.0');
end;

{ WebView2 Evergreen Runtime present? (docs/INSTALLER_WEBVIEW2_PLAN.md) }
function NeedWebView2: Boolean;
begin
  Result := not (HasWebView2(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\')
              or HasWebView2(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\')
              or HasWebView2(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\'));
end;

function GameRunning: Boolean;
var
  rc: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/c tasklist /FI "IMAGENAME eq amtrucks.exe" /NH | find /I "amtrucks.exe" >nul',
                 '', SW_HIDE, ewWaitUntilTerminated, rc) and (rc = 0);
end;

procedure InitializeWizard;
var
  notes: String;
begin
  notes := '';
  if NeedWebView2 then
    notes := notes + 'Microsoft Edge WebView2 Runtime is not on this PC. It draws the app''s window and will be installed in the background (Microsoft''s own installer, a small download).' + #13#10#13#10;
  if GameRunning then
    notes := notes + 'American Truck Simulator is running. The app installs fine, but its game plugin is only put into the game folder once ATS is closed (the app does it at its next start).' + #13#10#13#10;
  if notes <> '' then
    CreateOutputMsgPage(wpWelcome, 'Before installing', 'Good to know', notes);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  args: String;
  rc: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    args := '-m companion.install_setup uninstall --dir "' + ExpandConstant('{app}') + '"';
    if MsgBox('Also remove the Trucker Life plugin from the game folder (Trucker Life Core, and SPF / MotionCab if the app installed them)?',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      args := args + ' --game-files';
    if MsgBox('Also delete your app data (settings, ledger, calendar, driver voices)? Choose No to keep it for a later install.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      args := args + ' --data';
    Exec(ExpandConstant('{app}\runtime\python.exe'), args, ExpandConstant('{app}\app'), SW_HIDE, ewWaitUntilTerminated, rc);
  end;
end;
