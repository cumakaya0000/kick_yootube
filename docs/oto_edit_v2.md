# Oto Edit v2 sözleşmesi (3 Aralık 2026, kullanıcı isteği)

Kurgu: **[tepki anı 1-2 sn] → [olay, normal akış] → [son alan 2-3 sn: tepki tekrar, isteğe bağlı YORUM YAĞMURU]**.
Biten video + kapak + başlık + açıklama ayrı `hazir/` klasöründe toplanır; YouTube'a bağlanınca aynı kayıt yükleme kuyruğuna gider (otomatik yükleme YOK).
Olay klasöründeki `kesit.mp4` hiç değişmez. Küfür/kişisel bilgi içeren mesaj hiçbir listede çıkmaz (`uretim.grup.uygun_mu`), nick maskesi `gorsel.nick_maske`.

## 1. Medya (olayani/medya/) — ajan: medya
`oto_edit` ayarı (VARSAYILAN + config `oto_edit:`):
- `kanca_kaynak`: "tepki" (VARSAYILAN, ses tepesi) | "kanca_ani" (neden_olay saniyesi).
- `son_alan_sn`: 2.5 (0..6; 0 = son alan yok). Eskiden yoruma göre uzayan kuyruk artık yalnız `sirali` modda uzar.
- `yorum.mod`: "yagmur" (VARSAYILAN) | "sirali" (eski alt alta) | "yok" (son alan boş kalır, tepki tekrar eder). Eski `yorum.aktif=False` = "yok".
- `yorum.ses`: True ("tak" sesi, düşük seviye, kaynak sesi bastırmaz), `yorum.dolsun`: True (ekran dolana kadar seçilenler tekrar kullanılır), `yorum.tohum`: None → genel tohum.
- `yorum.yagmur_klasor`: None → `<olay>/yorumlar/yagmur/` PNG'leri; yoksa `<olay>/yorumlar/*.png`.
Yeni `olayani/medya/yagmur.py`:
- `plan(png_boyutlari, sure_sn, tohum, dolsun=True, G=1080, Y=1920) -> [{"i", "t", "x", "y", "aci", "olcek"}]` saf, tohumlu. Yorumlar RASTGELE: sağ, sol, üst, alt, çapraz
  (açı çoğu -18..18, bir kısmı ±25..55), üst üste biner, NİZAMİ DEĞİL; ilki ~0,15 sn'de, aralık giderek kısalır (tak… tak.. tak tak taktaktak), sürenin ~%85'inde ekran dolu
  (ızgara ölçümüyle alanın ≥%90'ı en az bir yorumla kaplı, dolsun=True iken). Yorumlar kalkmaz. Aynı PNG art arda / yan yana gelmez. Okunurluk: son gelenler üstte, ilk 6-8 yorum ≥0,25 sn görünür.
- `katman_uret(pngler, hedef, sure_sn, fps, tohum, ...)` -> saydam katman videosu (PIL kareleri tek tek ffmpeg'e boru; bellek ≤300 MB; pop: 0,08-0,12 sn'de 1,25→1,0 ölçek). ffmpeg'e tek ek girdi.
- `ses_uret(plan, hedef_wav, sure_sn)` "tak" sesleri; `onizleme(pngler, hedef_png, tohum, ...)` dolu ekranın tek kare görüntüsü (540x960, <2 sn).
`oto_edit.json`'a: `yorum_yagmuru: {tohum, adet, kaplama, son_alan_sn}`, `bolumler` adları kanca/olay/son_alan.

## 2. Servis (olayani/) — ajan: backend
`olayani/uretim/yorum_havuz.py`:
- `havuz(klasor) -> {"onerilen": [Y], "hepsi": [Y]}`; `Y = {"id","nick","renk","metin","saat","sayi","komik","neden"}` (id: kararlı kısa özet). `onerilen` = en çok yazılan + en komik
  (tekrar sayısı, gülme/şok yoğunluğu, kısa-özgün-olaya özel oluş; LLM gerekmez), en çok 40; `hepsi` = penceredeki uygun mesajlar, aynı metin tek satır + sayı, en çok 500.
- `otomatik_sec(klasor, adet=16, tohum=None) -> [id]`; `gorseller(klasor, idler) -> [Path]` → `<olay>/yorumlar/yagmur/NN_<id>.png` (yalnız bu seçim kalır, eskiler silinir; `uretim.gorsel.render`).
- `secim_oku(klasor) -> {"mod","idler","tohum"}` / `secim_yaz(klasor, **)` → `<olay>/yorum_secimi.json`.
`olayani/hesaplar.py`: yayıncının herkese açık kendi hesapları. Depo `data/yayinci_hesaplari.json`; programla gelen başlangıç `olayani/hesaplar_baslangic.json`.
- `al(slug) -> [{"tur","ad","url","kaynak":"elle|kick|baslangic","acik":bool}]` sıra: YouTube, Kick, Instagram (varsayılan açık), sonra TikTok, X, Discord, Twitch, Facebook (varsayılan kapalı). Kick her zaman var.
- `kaydet(slug, liste)`; `tara(slug)` Kick kanal sayfasındaki herkese açık sosyal alanlar (gecmis/liste.py gibi curl_cffi + ag.py, yayıncı başına günde en çok 1, 403/429 → sessizce dur); `elle` her zaman kazanır. URL doğrulanır (https, bilinen alan adı).
- `tesekkur_metni(slug) -> str`: "Teşekkürler <Ad>!" + açık hesaplar satır satır (`YouTube: …`). `youtube.oneri.kanal_linkleri` ve `aciklama_olustur` bunu kullanır; EN ALTTA olur (uyarı cümlesi üstünde kalır).
`olayani/yayin_metni.py`: `<olay>/yayin_metni.json` = {"baslik","aciklama","tesekkur","hashtagler","etiketler","kaynak":"elle|llm|sablon","elle_duzenlendi":bool}.
- `oku(klasor)`, `yaz(klasor, **alan)`, `tam_aciklama(klasor) -> str`, `uret(klasor, not_metni="", sunucu=None, uzerine_yaz=False) -> dict`. LLM görevi AYRI istemle, videoya göre (transkript + neden_olay + chat + kullanıcının notu);
  uydurma yok, kuralları `youtube/oneri.py` denetler. Kullanıcının elle yazdığı metnin üstüne sorulmadan yazılmaz. Yazar modeli: `data/modeller/aciklama/*.gguf` varsa o, yoksa Gemma (`analiz.llm.Sunucu` model yolu parametresi).
`olayani/hazir.py`: kök `sistem.veri_klasoru()/hazir/` (gitignore). Klasör adı `<YYYY-MM-DD>_<no>_<yayinci>`: `video.mp4` (sabit bağ, olmazsa kopya), `kapak.jpg`, `baslik.txt`, `aciklama.txt`, `bilgi.json`.
- `hazirla(klasor) -> dict`, `liste() -> [{"ad","yol","video","kapak","baslik","aciklama","yayinci","sure_sn","boyut","olay_klasoru","yuklendi","zaman","guncel"}]`, `metin_guncelle(ad, baslik, aciklama)`, `yuklendi(ad, deger)`, `kaldir(ad)` (yalnız hazir/ içini siler).
`olayani/edit_kuyrugu.py` (tek iş, arka iş parçacığı, kalıcı `data/edit_kuyrugu.json`, düşük öncelik, boş bellek <1,2 GB iken bekler):
- `ekle(klasorler, ayar=None, metin=True)`, `durum() -> {"calisiyor","isler":[{"klasor","durum":"bekliyor|calisiyor|tamam|hata|iptal","adim","yuzde","hata"}]}`, `iptal(klasor)`, `iptal_hepsi()`, `temizle()`, `dinle(cb)`. Adımlar: yorum görselleri → oto_edit → metin → hazir. LLM bütün iş için bir kez açılır, bitince kapanır.
- `olaylar_listesi(gun_sayisi=None) -> [{"klasor","tarih","no","yayinci","saat","puan","videoluk","etiket","edit":bool,"hazir":bool,"kapak","sure_sn"}]` kesiti olan olaylar, video puanına göre.

## 3. Arayüz (arayuz/) — ajan: frontend
Sol menüde yeni öğe **Oto Edit** (`oto_edit`, YouTube'dan önce, Ctrl+3; diğerleri kayar). `arayuz/ekranlar/oto_edit_ekrani.py` + `arayuz/ekranlar/yorum_secici.py` + `arayuz/depo_edit.py` (servis köprüsü, taklit modu).
- Sekme 1 **Düzenle**: solda kesitli olaylar (puana göre, çoklu seçim, "Seçilenleri hazırla (N)"), sağda 9:16 oynatıcı + ayarlar: Başta tepki anı (1 / 1-2 / 2 sn), Altyazı, Yakınlaştırma, Boşlukları kes,
  Sondaki alan (Yok / 2 / 2,5 / 3 / 4 sn), Yorumlar: **Boş bırak · Yağmur (en çok yazılan + en komik) · Ben seçeceğim · Alt alta**, "Tak" sesi. "Ben seçeceğim" → yorum seçici: iki liste (Önerilen / Bütün yorumlar), arama, tikle,
  seçili sayısı, "Karıştır", dolu ekran önizlemesi. [Videoyu hazırla] ilerleme + iptal.
- **Başlık ve açıklama alanı**: kullanıcı kendisi yazar; [Yapay zekâ yazsın] (isteğe bağlı kısa not alanı); altta "Teşekkürler" bölümü: yayıncının hesapları tikli liste + [Düzenle]/[Kick'ten getir]; tam açıklama önizlemesi + [Kopyala].
- Sekme 2 **Atılmaya hazır**: kart listesi (kapak, başlık, süre, yayıncı), oynat, metni düzenle, [Klasörü aç], [YouTube'a gönder] (bağlı değilse bağlama ekranına götürür, gizlilik varsayılanı mevcut düzenleyicideki gibi), "Yüklendi" işareti, kaldır (onaylı).
- Olay Detay'daki Oto edit bölümü aynı seçenekleri kullanır, [Oto Edit'te aç] eklenir. Ağır iş arayüz iş parçacığında çalışmaz. 1280x720, 1024x640, 800x600'de taşma yok. Üst katman bildirimleri mevcut `ust_katman` ile.

## Ortak kurallar
Windows: `subprocess(..., text=True, encoding="utf-8", errors="replace")`, `os.kill(pid,0)` yok, alt süreç `sistem.python_yolu` + `-m`, yazı tipi `uretim.gorsel._font`. Kod/ad/yorum Türkçe, mevcut üslup.
Dokunma ("Ev programı" oturumunda): .github/, paket/, tests/calistir.py, tests/conftest.py, tests/arayuz/conftest.py, olayani/{__init__,sistem,kilit,bekci,kurulum_oto,onizleme}.py, olayani/tailscale/, olayani/analiz/modeller.py,
arayuz/sihirbaz.py, arayuz/tepsi_hafif.py, arayuz/ortak/{kick_dersi,kick_kartlari,tema}.py, arayuz/ekranlar/ayarlar_kick.py, docs/ilerleme.md, docs/KULLANIM.md, README.md.
