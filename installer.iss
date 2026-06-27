; Inno Setup script for WPS Note Export Tool (directory-mode EXE)
; Requires Inno Setup: https://jrsoftware.org/isinfo.php
; Run build_exe.bat first to generate build\dist\WPS便签导出下载工具\

#define MyAppName "WPS便签导出下载工具"
#define MyAppVersion "1.0"
#define MyAppPublisher "WPS Note Tool"
#define MyAppExeName "WPS便签导出下载工具.exe"

[Setup]
AppId={{WPS-NOTE-TOOL-1234-5678}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=build\installer
OutputBaseFilename=WPS便签导出下载工具_安装程序
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "build\dist\{#MyAppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--install-deps"; StatusMsg: "Installing browser dependency, please wait..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
