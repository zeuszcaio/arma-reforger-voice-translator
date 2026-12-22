; Installer for Reforger Voice Translator (Inno Setup 6).
; Built by GitHub Actions (.github/workflows/build-exe.yml):
;   iscc /DAppVersion=2.00 installer\installer.iss
; Installs for the current user only (no admin needed) in
; %LOCALAPPDATA%\Programs\ReforgerVoiceTranslator, creates the Desktop and Start menu
; icons and an uninstaller. Your settings and key stay in %APPDATA%\ReforgerVoiceTranslator.

#ifndef AppVersion
  #define AppVersion "0.00"
#endif
#define AppName "Reforger Voice Translator"
#define AppExe "ReforgerVoiceTranslator.exe"

[Setup]
AppId={{6F1D3B2A-8C47-4E59-9A0B-3E2D7C5F1A64}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} v{#AppVersion}
AppPublisher=zeuszcaio
DefaultDirName={localappdata}\Programs\ReforgerVoiceTranslator
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=ReforgerVoiceTranslator-Setup-v{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
CloseApplications=force
RestartApplications=no
SetupIconFile=..\assets\icon.ico
LicenseFile=..\LICENSE
ShowLanguageDialog=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "czech"; MessagesFile: "compiler:Languages\Czech.isl"
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
english.DeleteData=Also delete your settings and your Groq key?%n%n(%1)
brazilianportuguese.DeleteData=Apagar também as suas configurações e a sua chave da Groq?%n%n(%1)
spanish.DeleteData=¿Borrar también tu configuración y tu clave de Groq?%n%n(%1)
russian.DeleteData=Удалить также ваши настройки и ключ Groq?%n%n(%1)
german.DeleteData=Auch deine Einstellungen und deinen Groq-Schlüssel löschen?%n%n(%1)
french.DeleteData=Supprimer aussi vos paramètres et votre clé Groq ?%n%n(%1)
polish.DeleteData=Usunąć też twoje ustawienia i klucz Groq?%n%n(%1)
czech.DeleteData=Smazat také tvá nastavení a klíč Groq?%n%n(%1)
ukrainian.DeleteData=Видалити також ваші налаштування та ключ Groq?%n%n(%1)
italian.DeleteData=Eliminare anche le tue impostazioni e la chiave Groq?%n%n(%1)
turkish.DeleteData=Ayarların ve Groq anahtarın da silinsin mi?%n%n(%1)

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; leftovers of the previous version
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\ReforgerVoiceTranslator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autoprograms}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\install_language.txt"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  { the program uses this to pick the menu and subtitle language the first time it runs }
  if CurStep = ssPostInstall then
    SaveStringToFile(ExpandConstant('{app}\install_language.txt'), ActiveLanguage, False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\ReforgerVoiceTranslator');
    if DirExists(DataDir) and not UninstallSilent then
      if MsgBox(FmtMessage(CustomMessage('DeleteData'), [DataDir]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
