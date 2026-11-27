; Trucker Life (the Framework, docs/FRAMEWORK.md; was "Trucker Life Base") - Windows installer (0.74.26, docs/MODULAR_BASE.md "Base next to dev on the same PC").
; Built by build_base_installer.py, which passes:  /DAppVersion=<build>  /DDist=<the compiled Base folder>
; Per-user install (no admin): %LOCALAPPDATA%\Programs\Trucker Life Base - its own folder, its own AppId, its own data
; (%LOCALAPPDATA%\TruckerLifeBase): installing or removing it never touches the dev app. The compiled app (Nuitka, no
; source) puts its own core into the game at its first start with ATS closed (core_swap.py); uninstalling gives the
; dev app's kept core back.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{9C3E6F2A-41B7-4D0E-B8A5-7E1F0C2D9B64}
AppName=Trucker Life
AppVersion={#AppVersion}
AppVerName=Trucker Life {#AppVersion}
AppPublisher=Trucker Life
DefaultDirName={localappdata}\Programs\Trucker Life
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=TruckerLife_Setup_{#AppVersion}
SetupIconFile=..\..\companion\assets\icon.ico
UninstallDisplayIcon={app}\TruckerLife.exe
UninstallDisplayName=Trucker Life
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
InfoBeforeFile={#Dist}\THIRD_PARTY_NOTICES.md

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
; 2026-11-05 (the maintainer: "TruckerLifeBase.exe must be TruckerLife.exe"): the old names go when installing over an older copy
Type: files; Name: "{app}\TruckerLifeBase.exe"
Type: files; Name: "{app}\TruckerLifeBase.bat"

[Files]
Source: "{#Dist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#WebView2}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedWebView2

[Icons]
Name: "{autoprograms}\Trucker Life"; Filename: "{app}\TruckerLife.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Trucker Life"; Filename: "{app}\TruckerLife.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebView2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime (the app's window)..."; Check: NeedWebView2; Flags: waituntilterminated
Filename: "{app}\TruckerLife.exe"; WorkingDir: "{app}"; Description: "Start Trucker Life"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\companion"

[Code]
const
  WV2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasWebView2(Root: Integer; Key: String): Boolean;
var
  pv: String;
begin
  Result := RegQueryStringValue(Root, Key + WV2, 'pv', pv) and (pv <> '') and (pv <> '0.0.0.0');
end;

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
    notes := notes + 'American Truck Simulator is running. The app installs fine, but its game plugin is only put into the game folder once ATS is closed (the app does it by itself).' + #13#10#13#10;
  if notes <> '' then
    CreateOutputMsgPage(wpWelcome, 'Before installing', 'Good to know', notes);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  rc: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    { the game plugin: the dev app's kept core back in, or ours out (never while ATS runs) }
    Exec(ExpandConstant('{app}\TruckerLife.exe'), '--release-core', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, rc);
    { SuppressibleMsgBox: a silent uninstall (/SUPPRESSMSGBOXES) keeps the data (No) instead of waiting for a click }
    if SuppressibleMsgBox('Also delete your Trucker Life settings and logs? Choose No to keep them for a later install.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(ExpandConstant('{localappdata}\TruckerLifeBase'), True, True, True);
  end;
end;
