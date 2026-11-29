; SPDX-License-Identifier: Apache-2.0
; Copyright (C) 2026 Arsmillis (https://github.com/Arsmillis/multiput)
; Inno Setup script for the multiput Windows installer. Built by tools\build_installer.bat.
; Installs per user (no admin prompt) into %LOCALAPPDATA%\Programs\multiput.

; The version comes from the VERSION file: tools\build_installer.bat passes /DAppVersion=...
#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif

[Setup]
AppName=multiput
AppPublisher=Arsmillis
AppPublisherURL=https://github.com/Arsmillis/multiput
AppCopyright=Copyright (C) 2026 Arsmillis
InfoBeforeFile=..\NOTICE
AppVersion={#AppVersion}
DefaultDirName={autopf}\multiput
DefaultGroupName=multiput
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build\installer
OutputBaseFilename=multiput-setup-{#AppVersion}
UninstallDisplayIcon={app}\multiput.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
; The built folder as it is: multiput.exe, multiputw.exe, the shared _internal\ libraries, firmware\
Source: "..\build\dist\multiput\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\NOTICE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Setup, updates, the speed test and the button mapping are all in the multiput window now.
Name: "{group}\multiput"; Filename: "{app}\multiputw.exe"
Name: "{group}\multiput (console window)"; Filename: "{app}\multiput.exe"
Name: "{group}\Uninstall multiput"; Filename: "{uninstallexe}"
Name: "{autodesktop}\multiput"; Filename: "{app}\multiputw.exe"; Tasks: desktopicon

[InstallDelete]
; Start-menu shortcuts of earlier versions, for the console tasks the window now does.
Type: files; Name: "{group}\multiput setup (flash the Pico).lnk"
Type: files; Name: "{group}\multiput update (Pico stays in place).lnk"
Type: files; Name: "{group}\multiput button mapping.lnk"
Type: files; Name: "{group}\multiput performance test.lnk"

[Run]
; The first start shows the setup window; after an update, multiput just starts.
Filename: "{app}\multiputw.exe"; Description: "Start multiput"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Safety net: the shared libraries folder, whatever is left in it.
Type: filesandordirs; Name: "{app}\_internal"

[Code]
// A running multiput keeps multiputw.exe and the libraries in _internal\ open, and Windows
// won't replace or remove files in use: an update would fail and an uninstall would leave
// them behind. So setup and the uninstaller close multiput first. Every multiput process
// holds "multiput-running" (multiput.py mark_running); before 0.8.1, the loop held "multiput".
const
  RunningMutexes = 'multiput-running,multiput';

function CloseMultiput(): Boolean;
var
  ResultCode, I: Integer;
begin
  Result := True;
  if not CheckForMutexes(RunningMutexes) then
    Exit;
  if SuppressibleMsgBox('multiput is running. Close it to continue?' + #13#10#13#10 +
      'The console stops getting input until you start multiput again.',
      mbConfirmation, MB_OKCANCEL, IDOK) <> IDOK then
  begin
    Result := False;
    Exit;
  end;
  // Ending it is safe: the Pico releases every input within a quarter of a second.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM multiputw.exe /IM multiput.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  for I := 1 to 50 do
  begin
    if not CheckForMutexes(RunningMutexes) then
      Exit;
    Sleep(100);
  end;
  Result := False;
  SuppressibleMsgBox('multiput is still running. Quit it from its tray icon, then try again.',
                     mbError, MB_OK, IDOK);
end;

function InitializeSetup(): Boolean;
begin
  Result := CloseMultiput();
end;

// Your settings and key live apart from the program, in %APPDATA%\multiput, and are kept by
// default: reinstalling or updating then continues where you left off, and the Pico only
// accepts the key it was set up with. The uninstaller offers to remove them (unticked).
var
  RemoveSettings: Boolean;

function AskAboutSettings(): Boolean;
var
  Form: TSetupForm;
  Note: TNewStaticText;
  Box: TNewCheckBox;
  ContinueButton, CancelButton: TNewButton;
begin
  Result := True;
  RemoveSettings := False;
  if UninstallSilent then
    Exit;  // keep them
  Form := CreateCustomForm(420, 150, False, True);  // unscaled: CreateCustomForm scales for the display itself
  try
    Form.Caption := 'Uninstall multiput';
    Note := TNewStaticText.Create(Form);
    Note.Parent := Form;
    Note.Left := ScaleX(16);
    Note.Top := ScaleY(16);
    Note.Width := Form.ClientWidth - ScaleX(32);
    Note.WordWrap := True;
    Note.AutoSize := True;
    Note.Caption := 'multiput keeps your settings and key in ' + ExpandConstant('{userappdata}\multiput') +
      ', so that reinstalling or updating continues where you left off: your button mapping stays, and ' +
      'your Pico only works with the key it was set up with. Remove them for a completely fresh start ' +
      '(you then set the Pico up again).';
    Box := TNewCheckBox.Create(Form);
    Box.Parent := Form;
    Box.Left := ScaleX(16);
    Box.Top := Note.Top + Note.Height + ScaleY(12);
    Box.Width := Form.ClientWidth - ScaleX(32);
    Box.Height := ScaleY(22);  // the default is too short for the text on scaled displays
    Box.Caption := 'Also remove my settings and key';
    Box.Checked := False;
    // Fit the window to its content, with the buttons below.
    Form.ClientHeight := Box.Top + Box.Height + ScaleY(20 + 24 + 16);
    ContinueButton := TNewButton.Create(Form);
    ContinueButton.Parent := Form;
    ContinueButton.Caption := 'Continue';
    ContinueButton.ModalResult := mrOk;
    ContinueButton.Default := True;
    ContinueButton.Width := ScaleX(80);
    ContinueButton.Height := ScaleY(24);
    ContinueButton.Left := Form.ClientWidth - ScaleX(16 + 80 + 8 + 80);
    ContinueButton.Top := Form.ClientHeight - ScaleY(16 + 24);
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := 'Cancel';
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;
    CancelButton.Width := ScaleX(80);
    CancelButton.Height := ScaleY(24);
    CancelButton.Left := Form.ClientWidth - ScaleX(16 + 80);
    CancelButton.Top := ContinueButton.Top;
    Result := Form.ShowModal() = mrOk;
    RemoveSettings := Result and Box.Checked;
  finally
    Form.Free();
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := CloseMultiput() and AskAboutSettings();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and RemoveSettings then
    DelTree(ExpandConstant('{userappdata}\multiput'), True, True, True);
end;
