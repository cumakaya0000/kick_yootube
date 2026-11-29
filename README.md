# Olay Anı

Kick yayınlarını takip eden, sohbet hareketlerinden önemli anları bulan ve bu anlardan kısa video kesitleri hazırlayan masaüstü uygulaması.

> Bu depo özeldir. Yalnızca GitHub deposu sahibinin davet ettiği hesaplar kaynak kodu indirebilir. Başka bir kullanıcıya erişim vermek için GitHub'da o kişinin hesabını özel depoya davet edin.

## Windows'ta tek komutla kurulum

Git yüklüyse PowerShell veya Komut İstemi'nde:

```powershell
git clone https://github.com/cumakaya0000/kick_yootube.git
cd kick_yootube
.\kurulum.bat
```

Alternatif olarak özel deponun **Code → Download ZIP** seçeneğiyle dosyaları indirin, ZIP'i açın ve `kurulum.bat` dosyasına çift tıklayın. Windows'ta Python 3.12 yoksa kurucu, `winget` üzerinden kurmak için önce izin ister. Python paketleri ile eksik medya araçlarını kurmadan önce de onay alır. Kurulum tamamlanınca uygulamayı konsol penceresi olmadan açar.

Kurucu Windows güvenlik uyarılarını, SmartScreen'i, UAC'yi veya PowerShell yürütme ilkesini atlatmaz. Gerekli bir kurulum Windows tarafından engellenirse ekrandaki uyarıyı inceleyin ve devam etmek istemiyorsanız reddedin. Hiçbir aşamada yönetici olarak sessiz kurulum yapılmaz.

### Kurulum neleri yapar?

- Python 3.12 ve bu proje için ayrı `.venv` sanal ortamını hazırlar.
- `requirements.txt` içindeki Python kitaplıklarını bu sanal ortama kurar.
- Eksikse FFmpeg, Cloudflare `cloudflared` ve mpv.net/libmpv bileşenlerini `winget` üzerinden kurmayı teklif eder. `winget` kendi kaynak, yayıncı ve Windows onaylarını gösterir.
- İlk çalıştırmada güvenli başlangıç ayarlarını `config.yaml` dosyasına kopyalar ve boş `.env` dosyasını oluşturur.
- Hesap kimlik bilgilerini istemez veya depoya göndermez.

Kurulum internet bağlantısı gerektirir. Winget yoksa Python/medya araçlarını Windows'un resmi veya yayıncıların indirme sayfalarından elle kurun; kurucu hiçbir güvenlik ayarını değiştirmez.

Kurucunun WinGet paket kimlikleri: [Python 3.12](https://github.com/microsoft/winget-pkgs/tree/master/manifests/p/Python/Python/3.12), [FFmpeg](https://github.com/microsoft/winget-pkgs/tree/master/manifests/g/Gyan/FFmpeg), [cloudflared](https://github.com/microsoft/winget-pkgs/tree/master/manifests/c/Cloudflare/cloudflared) ve [mpv.net](https://github.com/microsoft/winget-pkgs/tree/master/manifests/m/mpv/net). Kurulum yöneticisi bu bileşenleri yayıncıların paketlerinden edinir.

## Özellikler

- Kick yayıncılarının canlı/çevrimdışı durumunu ve sohbet mesajlarını izleme.
- Sohbet hızındaki sıçramaları olay olarak kaydetme; olay geçmişi, yayıncı filtreleri, sıralama ve detay ekranları.
- Olay çevresinden otomatik kesit indirme, video/kapak hazırlama, olayları görüntüleme ve silme.
- Canlı yayın videosu ile sohbeti izleme; küçük oynatıcı, büyütme ve tam ekran denetimleri.
- YouTube kesitlerini düzenleme ve Google OAuth ile yükleme: başlık, açıklama, kapak, görünürlük ve ek video ayrıntıları.
- Instagram Reels gönderi taslağı/iş akışı; Meta profesyonel hesap ve gerekli Meta izinleri gerekir.
- Ağ/proxy, dinleyici, kesit, bildirim ve medya ayarlarını yönetme.
- Ayarlardan erişilen hata kayıtları ve kopyalama.

YouTube veya Instagram'a yükleme, kullanıcının ilgili hesabı bağlamasını ve platformun istediği izinleri vermesini gerektirir. Otomatik yükleme ayarı kapalıyken uygulama kendi başına paylaşım başlatmaz.

## İlk açılış ve hesap ayarları

1. Ayarlar → Yayıncılar bölümünden izlemek istediğiniz Kick kanallarını ekleyin.
2. Kick dinleyici API'si için Kick Developer uygulamanızın `Client ID` ve `Client Secret` değerlerini yerel `.env` dosyasına girin. Örnek biçim `.env.example` içindedir. Bu değerleri mesajlarda, ekran görüntülerinde veya GitHub'a yüklenen dosyalarda paylaşmayın.
3. YouTube için Ayarlar/YouTube bölümünden Google OAuth masaüstü istemci JSON dosyanızı seçip Google hesabınızı bağlayın.
4. Instagram için Meta geliştirici uygulaması, profesyonel Instagram hesabı, bağlı Facebook Sayfası ve gerekli Meta izinleri gerekir.
5. Bağlantı sorunlarında Ayarlar → Ağ bölümünü kontrol edin. Başlangıç profili proxy kullanmadan doğrudan bağlantıyı dener; ağınıza göre uygulama içinden değiştirebilirsiniz.

## Geliştirme / elle çalıştırma

Windows'ta Python 3.12 ile:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe uygulama.py
```

Canlı video ve medya dönüştürme için FFmpeg (`ffmpeg`, `ffprobe`) ve uyumlu `libmpv` gerekir. `kurulum.bat` bunları kurmayı teklif eder. Bazı medya/analiz özellikleri ek indirme veya daha fazla disk alanı kullanabilir.

## Yerel dosyalar ve gizlilik

Şunlar makineye/hesaba özeldir ve Git tarafından yok sayılır: `.env`, `config.yaml`, `data/`, `output/`, `logs/`, OAuth/kimlik dosyaları, sanal ortam ve kurulumla gelen ikili medya dosyaları. `config.example.yaml` ve `.env.example` yalnızca boş/güvenli şablonlardır. Depoya yüklemeden önce Git değişiklik listesini gözden geçirin.

Uygulama yerel kayıtları proje klasöründeki `data/`, `output/` ve `logs/` içinde saklar. Depoyu ZIP veya Git ile indirmek bu kişisel verileri taşımaz.

## Lisans ve üçüncü taraflar

Arayüz simgeleri Lucide'dan gelir; lisans bilgisi `arayuz/ikonlar/LISANS.txt` dosyasındadır. Python bağımlılıkları ve FFmpeg, mpv/libmpv, cloudflared kendi yayıncılarının lisanslarına tabidir. Bunlar kurulum sırasında kendi yayıncılarından/WinGet kaynaklarından alınır; Windows'un yayıncı doğrulama ve izin ekranlarını geçmeyin.
