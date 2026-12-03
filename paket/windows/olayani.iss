; Olay Anı — Inno Setup 6 betiği (Türkçe sihirbaz). Derleme:  iscc paket\windows\olayani.iss   (önce PyInstaller + araclari_indir.ps1)
; Sürüm: ortam değişkeni OLAYANI_SURUM (yoksa paket\SURUM dosyası ya da 0.0.0). Kurulum yönetici izni İSTEMEZ (kullanıcı klasörüne).
#define KokDizin AddBackslash(SourcePath) + "..\.."
#define Surum GetEnv("OLAYANI_SURUM")
#if Surum == ""
  #define Surum "0.0.0"
#endif

[Setup]
AppId={{6F1B0F0E-7A57-4B7E-9C3E-0C1AE0A0E1A1}
AppName=Olay Anı
AppVersion={#Surum}
AppVerName=Olay Anı {#Surum}
AppPublisher=Olay Anı Kesit
DefaultDirName={localappdata}\Programs\OlayAni
DefaultGroupName=Olay Anı
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#KokDizin}\dist\kurulum
OutputBaseFilename=OlayAni-Kurulum-{#Surum}
SetupIconFile={#KokDizin}\paket\windows\olay-ani.ico
UninstallDisplayIcon={app}\OlayAni.exe
LicenseFile={#KokDizin}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "Turkish.isl"

[Tasks]
Name: "masaustu"; Description: "Masaüstüne kısayol oluştur"; GroupDescription: "Ek görevler:"
Name: "baslangic"; Description: "Windows açılışında tepside başlat"; GroupDescription: "Ek görevler:"; Flags: unchecked
Name: "modeller"; Description: "Yapay zekâ modellerini şimdi indir (konuşma çözme ~1,6 GB + özet modeli ~3,3 GB; internete göre uzun sürer, yarıda kalırsa uygulama ilk açılışta kaldığı yerden sürdürür)"; GroupDescription: "İsteğe bağlı büyük indirme:"; Flags: unchecked

[Dirs]
Name: "{localappdata}\OlayAni"

[Files]
Source: "{#KokDizin}\dist\OlayAni\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#KokDizin}\paket\windows\araclar\*"; DestDir: "{app}\araclar"; Flags: recursesubdirs createallsubdirs ignoreversion skipifsourcedoesntexist
Source: "{#KokDizin}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#KokDizin}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#KokDizin}\README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\Olay Anı"; Filename: "{app}\OlayAni.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Olay Anı"; Filename: "{app}\OlayAni.exe"; WorkingDir: "{app}"; Tasks: masaustu
Name: "{userstartup}\Olay Anı"; Filename: "{app}\OlayAni.exe"; Parameters: "--tepside"; Tasks: baslangic

[Run]
Filename: "cmd.exe"; Parameters: "/c ""{app}\OlayAni.exe"" modelleri_kur.py --pip-yok > ""{localappdata}\OlayAni\model_kurulum.log"" 2>&1"; StatusMsg: "Modeller indiriliyor (büyük dosya, bekle)..."; Flags: runhidden waituntilterminated; Tasks: modeller
Filename: "{app}\OlayAni.exe"; Description: "Olay Anı'nı şimdi başlat"; Flags: nowait postinstall skipifsilent

[Code]
procedure ProgramiKapat();
var kod: Integer;
begin
  // Çalışan Olay Anı (dinleyici, tünel, kesit...) varsa kibarca durdur; yoksa sessizce geç.
  if FileExists(ExpandConstant('{app}\OlayAni.exe')) then
    Exec(ExpandConstant('{app}\OlayAni.exe'), '--kapat', '', SW_HIDE, ewWaitUntilTerminated, kod);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  ProgramiKapat();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  ProgramiKapat();
  Result := True;
end;

function VeriKlasoru(): String;
begin
  Result := ExpandConstant('{localappdata}\OlayAni');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(VeriKlasoru()) and (not UninstallSilent()) then
  begin
    if MsgBox('Olay Anı kaldırıldı.' + #13#10 + #13#10 +
              'Kullanıcı verilerin de silinsin mi?' + #13#10 +
              '(ayarlar, chat kayıtları, indirilen modeller, çıktılar)' + #13#10 + #13#10 +
              VeriKlasoru() + #13#10 + #13#10 +
              'Hayır dersen verilerin korunur; yeniden kurarsan kaldığın yerden devam edersin.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(VeriKlasoru(), True, True, True);
  end;
end;
