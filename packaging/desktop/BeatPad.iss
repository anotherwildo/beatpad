; The Windows installer (Inno Setup): the app, and the CLAP and VST3 plugins.
;   iscc /DVersion=0.4.0 packaging\desktop\BeatPad.iss
; expects dist\Ouroboros BeatPad (from PyInstaller) and dist\plugins (BeatPad.clap, BeatPad.vst3)

[Setup]
AppId={{B81C4F2E-6E0B-4C0B-9C57-2E6C1B6A7D18}
AppName=Ouroboros BeatPad
AppVersion={#Version}
AppVerName=Ouroboros BeatPad {#Version}
AppPublisher=William Maitland
AppPublisherURL=https://williammaitland.net/apps.html#beatpad
AppSupportURL=https://github.com/anotherwildo/beatpad/issues
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=Ouroboros-BeatPad-{#Version}-Windows-Setup
DefaultDirName={autopf}\Ouroboros BeatPad
DefaultGroupName=Ouroboros BeatPad
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\Ouroboros BeatPad.exe
SetupIconFile=build\BeatPad.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
MinVersion=10.0.17763
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Types]
Name: "full"; Description: "The app and the plugins"
Name: "custom"; Description: "Choose what to install"; Flags: iscustom

[Components]
Name: "app"; Description: "Ouroboros BeatPad app"; Types: full custom
Name: "clap"; Description: "CLAP plugin (for DAWs that use CLAP)"; Types: full custom
Name: "vst3"; Description: "VST3 plugin (most DAWs)"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "Add a desktop shortcut"; Components: app; Flags: unchecked

[InstallDelete]
; an update replaces the app's own files, so none are left over from the old version
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Ouroboros BeatPad\*"; DestDir: "{app}"; Components: app; Flags: recursesubdirs ignoreversion
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "plugin\LICENSE"; DestDir: "{app}"; DestName: "LICENSE-plugins.txt"; Components: clap vst3; Flags: ignoreversion
Source: "dist\plugins\BeatPad.clap"; DestDir: "{commoncf64}\CLAP"; Components: clap; Flags: ignoreversion
Source: "dist\plugins\BeatPad.vst3\*"; DestDir: "{commoncf64}\VST3\BeatPad.vst3"; Components: vst3; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Ouroboros BeatPad"; Filename: "{app}\Ouroboros BeatPad.exe"; Components: app
Name: "{autodesktop}\Ouroboros BeatPad"; Filename: "{app}\Ouroboros BeatPad.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Ouroboros BeatPad.exe"; Description: "Open Ouroboros BeatPad"; Components: app; Flags: nowait postinstall skipifsilent
