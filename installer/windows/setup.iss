#define MyAppName "VideoTool"
#ifndef MyAppVersion
#error MyAppVersion is not defined. Build with installer\windows\build.ps1, which passes the contents of VERSION.
#endif
#define MyAppPublisher "ffmpeg-tool"
#define PayloadDir "..\payload"

[Setup]
AppId={{8C3A6E11-2B4F-4F1A-9E6B-4D2C8A71F0B3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=VideoTool-Setup-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\VideoTool.exe
SetupLogging=yes
CloseApplications=force
CloseApplicationsFilter=VideoTool.exe,python.exe,pythonw.exe
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
InfoBeforeFile=ffmpeg-notice.txt

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "stop-videotool.ps1"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\VideoTool.exe"; WorkingDir: "{app}"; Comment: "動画処理ツール"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\VideoTool.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autoprograms}\{#MyAppName} (ffmpeg 再取得)"; Filename: "{app}\runtime\python.exe"; Parameters: """{app}\tools\fetch_ffmpeg.py"" --dest ""{app}"""; WorkingDir: "{app}"

[Tasks]
Name: "desktopicon"; Description: "デスクトップにショートカットを作成"; GroupDescription: "追加アイコン:"; Flags: unchecked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\bin"
Type: files; Name: "{app}\videotool.log"

[Code]
procedure StopVideoToolProcesses;
var
  ResultCode: Integer;
  Script: String;
  Args: String;
begin
  ExtractTemporaryFile('stop-videotool.ps1');
  Script := ExpandConstant('{tmp}\stop-videotool.ps1');
  Args := '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '" -AppDir "' + ExpandConstant('{app}') + '"';
  Exec('powershell.exe', Args, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  NeedsRestart := False;
  StopVideoToolProcesses;
  Result := '';
end;

function FetchFFmpeg: Boolean;
var
  ResultCode: Integer;
  Cmd: String;
begin
  Cmd := '"' + ExpandConstant('{app}\tools\fetch_ffmpeg.py') + '" --dest "' + ExpandConstant('{app}') + '"';
  Result := Exec(
    ExpandConstant('{app}\runtime\python.exe'),
    Cmd,
    ExpandConstant('{app}'),
    SW_SHOW,
    ewWaitUntilTerminated,
    ResultCode
  ) and (ResultCode = 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'ffmpeg をダウンロードしています...';
    if not FetchFFmpeg then
    begin
      MsgBox(
        'ffmpeg のダウンロードに失敗しました。' + #13#10 +
        'スタートメニューの「VideoTool (ffmpeg 再取得)」から再試行してください。' + #13#10 +
        'インストール自体は完了しています。',
        mbError,
        MB_OK
      );
    end;
  end;
end;
