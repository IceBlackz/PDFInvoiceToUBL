#ifndef AppVersion
#define AppVersion "0.10.0"
#endif

[Setup]
AppId={{A4F9DF4F-2C10-4A74-9C10-2D2A2819D4D4}
AppName=Invoice AI UBL
AppVersion={#AppVersion}
AppPublisher=IceBlackz
AppPublisherURL=https://github.com/IceBlackz/PDFInvoiceToUBL
AppSupportURL=https://github.com/IceBlackz/PDFInvoiceToUBL/issues
AppUpdatesURL=https://github.com/IceBlackz/PDFInvoiceToUBL/releases
DefaultDirName={autopf}\Invoice AI UBL
DefaultGroupName=Invoice AI UBL
DisableProgramGroupPage=yes
OutputDir=..\..\release
OutputBaseFilename=InvoiceAI-{#AppVersion}-windows-x64-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest

[Files]
Source: "..\..\dist\InvoiceAI.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\RELEASE_NOTES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Invoice AI UBL"; Filename: "{app}\InvoiceAI.exe"
Name: "{autodesktop}\Invoice AI UBL"; Filename: "{app}\InvoiceAI.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Run]
Filename: "{app}\InvoiceAI.exe"; Description: "Launch Invoice AI UBL"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\RELEASE_NOTES.md"
Type: files; Name: "{app}\LICENSE.md"
