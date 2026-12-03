# Olay Anı Otomasyonu

Kick yayıncılarının canlı chat'ini dinler, chat hızı yayının kendi normaline göre aniden sıçrayınca "olay" sayar,
o anın videosunu (sıçramadan önceki ~25 sn + sonrası) otomatik keser, chat raporunu (PDF), yorum görsellerini ve montaj
malzemesini hazırlar. **Son seçimi her zaman sen yaparsın; hiçbir şey kendiliğinden YouTube'a yüklenmez.**
Masaüstü arayüzü (PySide6) ile gelir: yayıncı kartları, canlı önizleme, olay listesi, ayarlar.

## Kurulum

### Windows
1. [Sürümler (Releases)](../../releases) sayfasından `OlayAni-Kurulum-<sürüm>.exe` dosyasını indir ve çalıştır.
   Yönetici izni gerekmez; kullanıcı klasörüne kurulur. Başlat menüsü + (isteğe bağlı) masaüstü simgesi ve
   Windows açılışında tepside başlatma sorulur.
2. İçinde her şey var: program, ffmpeg, yt-dlp, mpv, cloudflared. Yapay zekâ modelleri (~5 GB) isteğe bağlıdır:
   kurulumda işaretlersin ya da uygulamadaki ilk kurulum sihirbazından sonra indirirsin (yarıda kalırsa devam eder).
3. Yükseltme: yeni `.exe`'yi çalıştır; çalışan program kendiliğinden kapatılır, ayarların ve verin korunur.
4. Kaldırma: Ayarlar > Uygulamalar. Verini (ayar, chat kayıtları, modeller) **sormadan silmez**.

### Linux (Arch, Ubuntu/Debian, Fedora)
```bash
curl -fsSL https://raw.githubusercontent.com/cumakaya0000/kick_yootube/main/paket/linux/kur.sh | bash
# modellerle birlikte (~5 GB, kaldığı yerden sürer):  ... | bash -s -- --modeller
# oturum açılışında tepside başlasın:                 ... | bash -s -- --otomatik-baslat
```
`sudo` kullanılmaz; her şey `~/.local/share/olayani` altına kurulur. Eksik sistem paketi (ffmpeg, libmpv, pango) varsa
betik çalıştırman gereken TEK komutu yazar; onayın olmadan sudo çalıştırmaz. Tekrar çalıştırmak güvenlidir
(yarıda kalan kurulum devam eder). Kaldırma: `olayani-kaldir` (verini de silmek için `--veriyi-de-sil`).

Kaynaktan (geliştirici): `python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python kur.py`

## İlk ayarlar
1. **Kick anahtarı:** kick.com/settings/developer'dan bir uygulama oluştur; Client ID ve Client Secret'ı uygulamadaki
   kurulum sihirbazına gir (ya da `.env.example` dosyasını `.env` olarak kopyalayıp doldur). Anahtarlar koda/depoya yazılmaz.
2. **Sabit adres (webhook):** Kick'in chat olaylarını yollayabilmesi için herkese açık bir HTTPS adres gerekir.
   Uygulama Cloudflare Tunnel (ücretsiz, geçici adres) ya da Tailscale Funnel / kendi sabit adresin ile çalışır;
   adresi Kick geliştirici panelindeki webhook alanına yapıştır.
3. **Yayıncılar:** Ayarlar'dan ekle/çıkar (abonelik kendiliğinden güncellenir).
4. **YouTube (isteğe bağlı):** Ayarlar > YouTube'dan Google hesabını bağla.
5. İnternet zayıfsa Ayarlar > Ağ'dan proxy tanımlayabilirsin; indirme/tarama/önizleme sınırları isteğe bağlıdır.

## Sorun giderme
- Uygulama açılmıyor: terminalde/PowerShell'de `olayani --duman` (Windows: `OlayAni.exe --duman`) bir tanı çıktısı verir; `--surum` sürümü gösterir.
- PDF/yorum görseli yok (Linux): `libpango` kurulu mu? Kurulum çıktısındaki komutu çalıştır.
- Canlı önizleme yok: libmpv (Linux) / `araclar\libmpv-2.dll` (Windows) gerekir.
- Chat gelmiyor: webhook adresi Kick panelindekiyle aynı mı, tünel açık mı kontrol et (Ana Ekran'daki durum bandı).
- Günlükler: Linux `~/.local/share/olayani/veri/logs`, Windows `%LOCALAPPDATA%\OlayAni\logs`.

## Gizlilik ve uyarı
- Chat kayıtları ve çıktılar yalnızca senin bilgisayarında kalır; veri başka yere gönderilmez. Anahtar/parola `.env` ya da
  işletim sisteminin anahtar deposundadır, depoya girmez.
- Video kesitleri yayından teknik araçlarla (yt-dlp/streamlink) alınır; bu Kick'in kullanım şartlarını etkileyebilir.
  Sorumluluk kullanıcıdadır; araç kibar kullanım sınırlarıyla çalışır (kapatılabilir/ayarlanabilir).
- Kesit yayıncıya aittir; yayınlamadan önce izin/telif durumunu sen değerlendirirsin.

Lisans: [LICENSE](LICENSE). Üçüncü taraf bileşenler: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
