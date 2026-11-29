# Olay Anı — Kullanım Kılavuzu

Bu uygulama Kick yayıncılarının chat'ini dinler, chat aniden hızlanınca bunu "an" (olay) olarak kaydeder ve
Shorts için malzeme hazırlar. Son seçimi her zaman sen yaparsın; YouTube'a hiçbir şey otomatik yüklenmez.

## 1. Açma
- Uygulama menüsünde veya masaüstünde **Olay Anı** simgesine tıkla.
- Uygulama zaten açıksa ikinci kez açılmaz, mevcut pencere öne gelir.
- Telefonun internet paylaşımı (hotspot) ve telefondaki proxy uygulaması (port 1080) açık olmalı.

## 2. Dinlemeyi başlatma
1. Sol alttaki **Dinlemeyi başlat**'a bas.
2. Uygulama önce tüneli (internete açılan geçici adres) açar, sonra Kick'e abone olur.
3. Ekranın üstünde **kırmızı bant** çıkarsa: tünel adresi değişmiş demektir.
   - Bandaki **Kopyala** ile adresi kopyala → **Kick ayarlarını aç** → Kick geliştirici sayfasında
     Webhook URL alanına yapıştır, kaydet → uygulamada **Güncelledim**'e bas.
   - Bunu yapmazsan chat mesajı gelmez.
4. Durdurmak için aynı yerde **Dinlemeyi durdur**.

> Tünel ücretsiz ve geçicidir. Uzun süre (yaklaşık 45 dk) kapalı kalırsa Cloudflare onu siler ve adres değişir.
> Bu yüzden tünel dinleyiciden bağımsız açık tutulur. Adres değişirse kırmızı bant kapanmaz, güncellemen gerekir.

## 3. Ekranlar
- **Ana Ekran:** her yayıncı için bir kart — canlı mı, chat hızı grafiği, bugünkü mesaj ve an sayısı.
  Canlı yayıncının kartında birkaç saniyede bir yayından küçük bir kare görünür (varsayılan 6 sn). Kesit kuyruğu kartı
  hangi olayın videosunun indiğini gösterir.
  Karta tıklayınca **Yayıncı Detay** açılır: solda canlı video (360p, ses kapalı — hoparlöre bas), sağda chat.
  Chat görüntüyle eşitlenir (görüntü canlıdan birkaç saniye geride gelir, chat ona göre akar). Yukarı kaydırırsan
  akış durur; **Canlıya dön** ile geri dönersin. Sayfadan çıkınca ya da pencereyi küçültünce video tamamen durur.
- **Olaylar:** bulunan bütün anlar (en yenisi üstte). Her satırda güç puanı (chat normalin kaç katı hızlandı),
  en çok yazılan mesaj ve dosya durumları var.
- **Olay Detay:** bir ana tıklayınca açılır — o anın chat'i, hız grafiği, yorum görselleri, kesit durumu.
- **Ayarlar:** Yayıncılar, Tespit (eşikler), Görseller (nick gizleme), Bildirimler, İndirme klasörleri, Başlangıç,
  Ağ (proxy), Webhook / Tünel, **Kesit** (pencere süreleri), **Önizleme** (kare sıklığı, detay videosu, günlük veri sınırı).
- Üst çubukta **Bugün önizleme X MB** önizlemenin bugün ne kadar internet harcadığını gösterir. Ayarlar → Önizleme'de
  günlük sınır koyabilirsin; sınır dolunca yalnız önizleme durur, chat ve kesitler etkilenmez.

## 4. Bir an bulunduğunda
1. Masaüstü bildirimi gelir: yayıncı, güç puanı, saat. Hemen Kick'te klip almak istersen şimdi al.
2. Uygulama kendiliğinden şunları hazırlar (`output/<tarih>/<no>_<yayıncı>_<saat>_puan<X>/`):
   `chat_tam.pdf`, `en_cok_yazilanlar.pdf`, `yorumlar/01.png...`, `kesit_bekliyor.txt` (VOD'daki dakika ve
   önerilen kesit aralığı), `meta.json`.
3. **Etiketle:** Olaylar ya da Olay Detay'da **Gerçek** veya **Sahte** (+ kısa sebep) seç. Bu etiketler ileride
   sahte sıçramaları otomatik ayıklamayı öğretmek için kullanılacak. Hiçbir an otomatik elenmez.

## 5. Kesit (video)
- **Otomatik:** bir an bulunduktan kısa süre sonra video yayın kaydından kendiliğinden indirilir (güç puanı yüksek olan önce):
  - `kesit.mp4`: sıçramadan 25 sn önce başlar; chat'in normale döndüğü an ile yayıncının en yüksek sesli tepkisinden
    hangisi daha geçse, ondan 5 sn sonra biter. En az 20, en çok 45 sn. Chat hiç durulmadıysa en uzun kesit alınır.
  - `kesit_genis.mp4`: sıçramadan 60 sn önce → 30 sn sonra (kurgu için yedek).
  - `kapak.jpg` ve chat'te paylaşılan Kick klipleri (`klipler/`).
  - Bütün süreler Ayarlar → Kesit'ten değişir. Olay Detay'da oynatıcının altında kesitin neden orada bittiği yazar.
- **Asıl an burada:** Olay Detay'da videoyu izlerken olayın gerçekten olduğu yerde bu düğmeye bas (yanlışsa **Geri al**).
  Bir yayıncı için 20 işaret birikince Ayarlar → Kesit o yayıncıya uygun başlangıç payını önerir; **Uygula** ile kullanırsın.
- Kesit programı eksik bandı çıkarsa terminalde proje klasöründe: `.venv/bin/python kur.py --onar`
- **Elle (yedek):** Kick'ten klibi indir. İndirilenler klasörü (~/Downloads, ~/İndirilenler) izlenir: andan sonraki 30 dk içinde
  inen .mp4 için **"Bu klip hangi olaya ait?"** sorulur. Onaylayınca klip `kesit.mp4` olur.
- Ya da Olay Detay'da **Kesit ekle** ile dosyayı kendin seç.
- Sonra kendiliğinden üretilir: `tepki.mp4` (en yüksek sesli 1-2 sn), `ses_ham.m4a` (orijinal ses, kayıpsız),
  `ses_kurgu.wav` (48 kHz), `taslak.mp4` (dikey 1080x1920 taslak).
- Klasörü açmak için **Klasörü aç**.

## 6. Ağ / telefon proxy'si
- Ayarlar → Ağ → **Telefonun adresini otomatik bul (önerilen)** açık kalsın. Telefonun IP'si değişse de uygulama
  yeni adresi kendisi bulur (en geç ~30 sn).
- **Şimdi kontrol et**: yeşil = sorun yok; sarı = telefon bulundu ama proxy uygulaması kapalı; kırmızı = telefon
  bulunamadı, elle yazılan adres kullanılır.
- "Proxy kullan" anahtarını açıp kapatmak dinleyicinin yeniden başlatılmasını gerektirir.

## 7. Sorun olursa
- Chat gelmiyor: üstte kırmızı bant var mı? (Kick'e yeni adresi gir.) Ayarlar → Ağ → Şimdi kontrol et.
- Uygulama kapandı: tekrar aç; dinleyici kaldığı yerden devam eder. Kayıtlar `logs/` klasöründe.
- Bilinen sınırlar: `docs/ilerleme.md` sonundaki "Bilinen sınırlar" bölümü.
