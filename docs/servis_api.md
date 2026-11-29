# Servis API v2 (olayani/servis.py) — frontend için

Qt'ye bağlı değil, saf Python: `from olayani import servis as sv`. Zamanlar **unix saniyesi (float)**; "saat" alanları Kick/TR saati `HH:MM:SS`.
Dönen nesneler **dataclass**'tır (`sv.dataclass_sozluk(x)` ile sözlüğe çevrilir). Proje kökü: `OLAYANI_KOK` (modülleri import etmeden ÖNCE).
Tasarım adı farkı olan yerler "**tasarım:**" ile belirtilmiştir.

## Thread kuralı
| Sınıf | Fonksiyonlar |
|---|---|
| **AĞ (thread'de çağır)** | `yayinci_dogrula`, `yayinci_ekle`, `ag_testi`/`proxy_dene`, `adres_kontrol`, `yayin_bilgisi_yenile` |
| **Uzun/bloklayıcı (thread)** | `durdur` (≤60 sn), `zorla_durdur`, `yeniden_baslat`/`yeniden_dene`, `tunel_durdur` (≤30 sn), `tespiti_calistir`, `tespit_onizleme`, `olay_ara`, `olay_toplam_boyut`, `yorumlari_yenile` (sn), `kesit_ekle` (farklı diskten kopyalıyorsa), `istatistik_oku` (ilk çağrı: büyük kayıtta sn) |
| **Hızlı (UI thread'de olur, ağ yok, ms)** | `durum_oku`, `tunel_durum`, `adres_durumu`, `adres_onaylandi`, `istatistik_oku` (sonraki çağrılar), `yayinci_ozet`, `hiz_serisi`, `yayin_bilgisi_oku`, `chat_*`, `olay_chat`, `olay_ayrinti`, `olay_dosya_durumu`, `olay_ilerleme`, `olaylari_getir`, `olay_filtre`, `kick_url`, `olay_kick_url`, `klip_tara`, `klip_*`, `ayarlari_*`, `baslat` (~3 sn bekler: thread tercih), `tunel_baslat` (~1 sn) |

Önerilen: `durum_oku()` + `istatistik_oku()` QTimer ile 2-3 sn'de bir. Hatalar: `ServisHatasi(mesaj, ayrinti)` ← `AgHatasi`, `AyarHatasi(.hatalar)`, `DinleyiciHatasi`; hepsi Türkçe, kullanıcıya gösterilebilir.
`olay` parametresi her yerde: `Olay` nesnesi **ya da** `(tarih, no)` demeti **ya da** `{"tarih":..., "no":...}`.

## 1) Dinleyici yönetimi (dinleyici = `dinle.py`, ayrı süreç; arayüz kapansa da yaşar)
- `surec_bul()` → `DinleyiciSurec(pid, baslangic, kaynak, komut)` | None. Komut satırından açılan da bulunur (pid dosyası + /proc taraması).
- `baslat(yayincilar=None, sure=0, abonelik_birak=False)` → pid. **Tek dinleyici:** başlatma kilitli + `dinle.py` kendi flock kilidini (`data/durum/dinleyici.kilit`) alır; ikinci kopya "zaten çalışıyor" ile `DinleyiciHatasi`. Tüneli AÇMAZ (tutucuyu başlatır/kullanır).
- `durdur(zaman_asimi=60)` → `DurdurSonucu(durdu, pid, sure_sn, mesaj)`; `zorla_durdur()` → bool; `yeniden_baslat(yayincilar=None)` (= `yeniden_dene`) → yeni pid.
  Dinleyici durunca **tünel tutucu açık kalır** (adres korunur).
- `webhook_yeniden_ac()` → çalışan dinleyiciye SIGUSR1: tutucuya tüneli yeniden açtırır (adres değişebilir!). `tunel_yeniden_ac()` aynısını doğrudan tutucuya yapar.

## 2) Canlı durum: `durum_oku(eski_sn=20) -> DinleyiciDurumu`
Eski alanlar aynen: `calisiyor, yanit_veriyor, durum` (`kapali|aciliyor|calisiyor|hata|yanit_vermiyor`), `mesaj, pid, dosya_yasi_sn, adim, baslangic_zamani, hata_mesaji,
yeniden_deneme_sn, webhook_url, webhook_adresi_degisti, eski_adres, tunel_durumu, tunel_acik, son_saglik, kick_webhook_acik, ag_durumu, sayac, uyarilar, yayincilar, yeni_surum`.
**Yeni:**
- `tunel: TunelDurumu` ve `adres: AdresDurumu` — **dinleyici kapalıyken de dolu** (aşağıda).
- `sessizlik: [SessizYayinci(yayinci, dk)]` — dinleyici çalışıyor, yayıncı CANLI ama `dinleyici.sessiz_bant_sn` (varsayılan 120 sn) boyunca mesaj yok → uyarı bandı verisi ("X'te 3 dk'dır mesaj yok").
- `sayac.mesaj_bugun` artık **diskten** (TR günü toplamı; dinleyici yeniden başlasa da sıfırlanmaz). `sayac.kayip` = bugünkü olası kayıp (tünel tutucu sayar).
- `YayinciDurumu` yeni alanlar: `bugun_mesaj` (diskten), `sessiz_dk` (None ya da dk).
- Durum dosyası bozuk/sözlük değilse `durum="yanit_vermiyor"` (düzeltildi).

## 3) Tünel tutucu (`olayani/tunel_servisi.py`, ayrı süreç) — KRİTİK DEĞİŞİKLİK
Neden: geçici trycloudflare tüneli, bağlayıcı bağlı değilken Cloudflare tarafından silinir → adres değişir → Kick eski adrese yollar. Tutucu cloudflared'ı **dinleyiciden bağımsız, sürekli açık** tutar; kendi sağlık testi (60 sn) ve yeniden açması vardır; dinleyici kapalıyken Kick 502 alır, tünel silinmez. Çökerse aynı kimlikle aynı adrese döner. Sağlayıcı soyutlaması: `tunel_servisi.SAGLAYICILAR` (ileride Tailscale Funnel / hesaplı Cloudflare eklemek = `Saglayici` alt sınıfı + `config.yaml → tunel.saglayici`).
- `tunel_baslat()` → pid (zaten çalışıyorsa mevcut). Adres 5-60 sn'de hazır olur → `tunel_durum()`'dan izle.
- `tunel_durdur(zaman_asimi=30)` → bool. **Uyarı:** uzun kapalı kalırsa adres değişir; arayüz onay istemeli.
- `tunel_yeniden_ac()` / `tunel_durum()` → `TunelDurumu`:
  `calisiyor` (tutucu süreci var), `durum` (`kapali|aciliyor|calisiyor|yeniden_aciliyor|hata|yanit_vermiyor`), `mesaj`, `pid`, `webhook_url` (tam adres …/kick/webhook), `acik`,
  `son_saglik(zaman, basarili)`, `alici_hazir` (8787'de dinleyici alıcısı var mı), `adres_degisti_zamani`, `eski_adres`, `acilis_zamani`, `yeniden_acma_sayisi`,
  `kayip_bugun`, `kayip_toplam`, `hata_mesaji`, `saglayici`, `dosya_yasi_sn`, `son_mesaj_sn_once` (en son webhook mesajı kaç sn önce; 0 = hiç).
- Dosya: `data/durum/tunel_durum.json` (atomik, 5 sn), kilit `tunel_tutucu.kilit`, log `logs/tunel_servisi.log`.

## 4) Adres onayı ve uyarı bandı
- `adres_durumu()` → `AdresDurumu(mevcut, onayli, degisti, onaylandi_mi, onay_zamani, adres_degisti_zamani, dogrulama, dogrulama_mesaj, ilk_kurulum, adres_dogrulama, ilk_mesaj_zamani_adres_sonrasi)`.
  - `ilk_kurulum` (hiç onay yok): bant "Webhook adresini Kick'e bir kez gir" desin; `ilk_kurulum=False ve degisti=True` ise "Webhook adresi değişti". Dinleyici uyarı metinleri de aynı ayrımı yapar.
  - **Kırmızı kapatılamaz bant:** `degisti == True` (şimdiki adres ≠ kullanıcının onayladığı adres; hiç onay yoksa da True, `onaylandi_mi=False`). Bantta `mevcut` adresi göster + "Güncelledim" düğmesi.
  - `dogrulama` (iç): `None|dogrulaniyor|dogrulandi|dogrulanamiyor|mesaj_gelmedi`; `dogrulama_mesaj` hazır Türkçe cümle ("İlk mesaj bekleniyor...", "Doğrulanamıyor: canlı yayıncı yok.", "Doğrulanamıyor: dinleyici kapalı...", "Mesaj gelmedi — adresi kontrol et.", "Adres doğrulandı...").
  - **tasarım:** `adres_dogrulama` = `bekliyor` (onay yok/doğrulanamıyor) | `dogrulaniyor` | `zaman_asimi` (=mesaj_gelmedi, 3 dk) | `cozuldu` (=dogrulandi).
- `adres_onaylandi(adres=None)` → `AdresDurumu`: "Güncelledim" düğmesi. Adresi `data/durum/adres_onay.json`'a kalıcı yazar, doğrulamayı başlatır; durum `adres_durumu()`/`durum_oku().adres` ile izlenir (2-3 sn'de bir çağır; durum değişince diske yazılır). Doğrulama: onaydan sonra chat kayıt dosyasına ilk mesaj yazılınca "dogrulandi"; canlı yayıncı yoksa/dinleyici kapalıysa "dogrulanamiyor"; dinleyici açık + canlı yayıncı varken 3 dk mesaj yoksa "mesaj_gelmedi".
- `adres_kontrol()` → `AdresTesti` (webhook adresine dışarıdan GET; AĞ). Tutucu açık + dinleyici kapalıyken 502 normaldir (`ok=False`).

## 5) İstatistik (diskten; dinleyici kapalıyken de dolu)
Önbellek `data/onbellek/istatistik.json` (artımlı: sadece dosyalara eklenen yeni baytlar taranır; ilk açılış 4,8 MB kayıtta ~15 ms). TR günü baz alınır.
- `istatistik_oku()` → `Istatistik(genel, yayincilar=[YayinciOzet])` (config sırasıyla).
  `GenelIstatistik`: `mesaj_bugun_disk, mesaj_dun, mesaj_dun_ayni_saate_kadar` (dün 00:00 → dünün şu anki saati; "Dünden %8 fazla" kıyası için), `bugun_an_sayisi, kayip_bugun, kayip_orani (0..1), dakika_toplam_mesaj (son 60 sn, hepsi), hesaplandi`.
- `yayinci_ozet(ad)` → `YayinciOzet`: `ad, canli, baslik, kategori, izleyici, izleyici_tepe, kucuk_resim_url, kucuk_resim` (yerel jpg yolu ya da None), `avatar_url, avatar_yol` (yerel profil fotoğrafı dosyası, ör. data/onbellek/avatar/elraenn.webp; inmediyse `""`; canlı değilse kartta bunu göster), `yayin_baslangic, yayin_sn,
  son_yayin_bitis` (canlı değilse son chat mesajı zamanı; API bitiş vermiyor; 0=bilinmiyor), `son_yayin_sure_sn, bugun_mesaj, bugun_an_sayisi, son_an` (`SonAn(no, tarih, saat, puan, sn_once, zaman)` | None; son 7 günün en yenisi),
  `hiz_30dk[60]` (30 sn kova), `hiz_2sa[60]` (2 dk kova), `hiz_bugun[]` (10 dk kova, TR gün başından şimdiye), `hiz_bugun_baslangic, hiz_bugun_saatlik[24]` (TR saatleri), `yayin_araliklari [[bas,bit]]`
  (chat etkinliği aralıkları, son 48 sa; 15 dk'dan uzun sessizlik = boşluk), `dun_ayni_saate` (yayıncı başına aynı kıyas), `kick_dogrulandi` (**False = Kick kanalı döndürmedi → "KICK'TE DEĞİL" rozeti**; henüz yayın bilgisi alınmadıysa True), `son_mesaj_zamani, son_mesaj_sn_once, sessiz_sn, son_dk_mesaj`.
- `hiz_serisi(ad, aralik)` (`"30dk"|"2sa"|"bugun"|"saatlik"`) → `{"baslangic" (ilk kovanın unix zamanı), "kova_sn", "sayilar"}`. **`sayilar` kova başına mesaj SAYISIDIR (msj/dk değil); msj/dk = `sayi * 60 / kova_sn` — dönüşümü arayüz yapar.** Geçersiz `aralik` → `AyarHatasi`.
- "Son yayın 3 saat önce": `son_yayin_bitis` (veya `son_mesaj_sn_once`). Kayıp oranı: `genel.kayip_orani`.

## 6) Yayın bilgisi (resmi API GET /public/v1/channels)
- Dinleyici çalışırken 60 sn'de bir kendisi yeniler (`dinleyici.yayin_bilgisi_sn`); kapalıyken `yayin_bilgisi_yenile(en_az_aralik_sn=50)` **thread'de** (AĞ; hız sınırı: dosya 50 sn'den tazeyse ya da son deneme (başarılı/başarısız) 50 sn içindeyse istek atmaz, eski veriyi döner → arayüz 60 sn'de bir rahatça çağırabilir). Dinleyici çalışırken bilgi dinleyicinin yazdığı dosyadandır (aynı `yayin_bilgisi_oku()`) → `{ad: YayinBilgisi}`.
- `yayin_bilgisi_oku()` → `{ad: YayinBilgisi(ad, canli, baslik, kategori, izleyici, yayin_baslangic, yayin_sn, thumbnail_yol, thumbnail_url, dil, kick_dogrulandi, son_canli_zamani, yas_sn)}` (dosyadan, hızlı).
- Thumbnail güvenliği: yalnız `https://*.kick.com`, yönlendirme yok, ≤3 MB, `Content-Type: image/*`, Pillow doğrulaması (≤20 MP). Dosya: `data/onbellek/thumb/<ad>.jpg` (480px, ETag'li, en çok 2 dk'da bir indirilir; çevrimdışıyken son görülen kalır). Yeni yayın başlangıçları `yayinlar.jsonl`'e yazılır.

## 7) Kick bağlantıları
- `kick_url(yayinci)` → str: canlıysa `https://kick.com/<ad>`, değilse `.../videos`.
- `olay_kick_url(olay)` → `KickBaglanti(url, tur "kanal"|"videolar", vod_sn, vod_zamani "H:MM:SS", mesaj)`. VOD doğrudan bağlantısı belgelenmemiş → arayüz "VOD'da 8:34:31" yazsın. Mantık tek yerde (`servis.olay_kick_url`).

## 8) Chat
`ChatSayfa(mesajlar, imlec, kesildi)`; `ChatMesaj`: `zaman, saat, mesaj_id, nick, renk` (#RRGGBB|None), `rozetler=[Rozet(tip, metin, adet)]` (tip: `subscriber|moderator|vip|og|founder|sub_gifter|verified|broadcaster`),
`icerik` (ham), `parcalar=[Parca(tur "metin"|"emote", metin, emote_id, ad)]`, `yanit=Yanit(mesaj_id, nick, icerik)|None`, `isaret={"kufur":bool,"kisisel":bool}` (backend-2 `uretim/hassas.py`; modül yoksa False).
**tasarım eşlemesi:** `id=mesaj_id`, `nick_renk=renk`, `mesaj=icerik`, `rozetler[i].tip` = tasarımdaki rozet adı, emote parçasında `metin=ad`; `emoji` parça türü yok (Unicode emoji `metin` içinde gelir). Emote/rozet resim URL'si yok (resmi belgede yok).
- `chat_akisi(ad, son=300)` (= **tasarım:** `chat_son(ad, n)`) → son mesajlar + `imlec`.
- `chat_yeni(ad, imlec, en_fazla=2000)` (= `chat_akisi_oku(ad, konum)`) → imleçten sonrası + yeni imleç; gün değişimini kendisi aşar. 1 sn'de bir çağrılabilir. Dinleyici kapalıysa boş döner.
- `olay_chat(olay, once=60, sonra=60, kova_sn=5)` → `OlayChat(mesajlar, hiz=HizSerisi(baslangic, kova_sn, sayilar, olay_kova), olay_an, bas, son, kesildi)`.

## 9) Olaylar
Eski: `gunleri_listele, olaylari_getir(gun=None, yayinci=None), etiketle(tarih,no,etiket,sebep), etiketi_kaldir, onceki_sebepler, klasoru_ac, tespiti_calistir, bildirim_akisi(son), olay_akisi_oku(konum)`, `Olay` aynı.
- `olay_ayrinti(olay)` → `OlayAyrinti`: `olay, dosyalar={ad: {durum: hazir|uretiliyor|bekleniyor|beklemede|hata, boyut, yol, hata_mesaji, adet}}` (beklemede = kesit gelmeden üretilemeyen medya dosyaları),
  `yorumlar[str PNG yolları], yorum_kaynaklari` (uretim_durumu.json'daki kayıtlar), `en_cok_yazilanlar=[EnCokAyrinti(metin, adet, farkli_kisi, ornekler)]` (≤10; emote `:ad:`), `hiz_serisi_olay[121]` (olay anı ±60 sn, 1 sn),
  `pencere_baslangic, pencere_bitis, kick_url, vod_etiket, klip_bekliyor, isaretli_mesaj_sayisi, mesaj_sayisi`.
- `olay_dosya_durumu(olay)` → `DosyaDurumu(klasor_yolu, kalemler=[DosyaKalemi(ad, durum var|yok|uretiliyor|hata, yol, adet, boyut, mesaj)], uretiliyor, hata_var, kesit_var, uretim_durumu, uretim_medya, kanca)`.
  Kalemler: chat_tam.pdf, en_cok_yazilanlar.pdf, yorumlar, meta.json, kesit_bekliyor.txt, kesit.mp4, tepki.mp4, ses_ham.m4a, ses_kurgu.wav, taslak.mp4.
- `olay_ilerleme(olay)` → `{uretiliyor, asama ("doldur"|"kesit"|""), hazir, toplam, hata[ad], medya, uretim}`.
- `kesit_ekle(olay, dosya_yolu, degistir=False)` → `KesitSonucu(klasor_yolu, kesit_yolu, tasindi, pid, yedek_yolu)`: dosyayı `kesit.mp4` yapar (aynı dosya sisteminde TAŞIR, değilse KOPYALAR), arka planda (ayrı süreç) `olayani.medya.kesit_isle(klasor)` başlatır. `.mp4` değilse `AyarHatasi`; kesit varsa `degistir=True` istenir; değiştirilirken eski dosya `kesit_onceki.mp4` olarak yedeklenir (tek yedek, varsa üzerine yazılır) ve `yedek_yolu` döner. Kaynak sembolik bağsa her zaman KOPYALANIR. `kesit_isle_yeniden(olay)` → pid.
- `yorumlari_yenile(olay, sadece=None)` → [yeni PNG yolları] (`sadece=[1,3]`: yalnız bu görseller yenilenir (01.png = 1), diğerleri aynen kalır, yeni mesaj eskisiyle/kalanlarla aynı olmaz; eskiler `yorumlar_onceki/`'ne yedeklenir; backend-2 dosyalarına dokunulmadı: tam yeniden seçim + kalanları yedekten geri koyma ile yapılır); `yorumlari_geri_al(olay)` → bool.
- `olayi_yeniden_uret(olay, dosya=None)` → `{"doldur": bool, "kesit_pid": int|None}`; `uretimi_yenile(olay)` → bool.
- `olay_filtre(tarih_aralik=None, yayincilar=None, etiket=None, puan_min=None, puan_max=None, siralama="no")` → `[Olay]` (etiket `gercek|sahte|yok`; siralama `no|puan|yeni|eski`).
- `olay_ara(metin, filtreler=None)` → `[{"olay": Olay, "eslesen": [str]}]`. `olay_toplam_boyut()` → bayt (output/). `olay_klasoru(olay)` → Path.
- **Otomatik üretim:** yeni olay bulununca (dinle.py canlı tespit, `tespiti_calistir`) `olayani.uretim.olay_klasorunu_doldur(klasor)` arka planda çağrılır (tek işçi, sırayla; idempotent; olay puanı güncellenince tekrar). Modül hata verirse/yoksa loglanır, olay yine kaydedilir; durum olay klasöründe `uretim_kanca.json`.
- **Durum dosyaları (olay klasöründe):** `uretim_durumu.json` (backend-2), `uretim_medya.json` (medya), `uretim_kanca.json` (servis): `{ "doldur"|"kesit": {durum: bekliyor|calisiyor|bitti|hata|modul_yok, baslangic, bitis, mesaj, pid, sonuc} }`. `meta.json` her tespitte birleştirilerek yazılır (başkalarının anahtarları korunur).

## 10) Klip eşleştirme (indirme izleyici, `olayani/indirme.py`)
- `klip_tara()` → `[KlipBulgusu(dosya, boyut, zaman, adaylar=[KlipAday(olay_klasoru, tarih, no, yayinci, kick_saati, fark_dk, kesit_var, guc, etiket)])]` (hızlı; 5 sn'de bir). Dinleyici açıkken aynı bulgu bildirim akışına `tur="klip_bulundu"` olarak da düşer (`ham`: dosya, boyut, zaman, adaylar).
- `klip_bilgisi(dosya)` → `{sure_sn, genislik, yukseklik, fps, boyut, kucuk_resim_yolu}` (ağ yok; ffprobe/ffmpeg ile ortadan tek kare, `data/onbellek/klip_kucuk/`; THREAD; sembolik bağ/okunamayan dosyada `ServisHatasi`).
- `klip_eslestir(dosya, tarih, no, degistir=False)` → `KesitSonucu` (kesit_ekle + izleyiciye "kabul"); `klip_yoksay(dosya)` (bir daha sorulmaz); `klip_sonra(dosya)` (kayıt yok).
- Not: aday `olay_klasoru` yolunun üst klasör adı tarihtir (`output/<tarih>/...`).

## 11) Ayarlar
- `ayarlari_oku()` → `Ayarlar(yayincilar, proxy_kullan, proxy, tespit{}, dinleyici{}, bildirim{ses,masaustu,klip_sor,sessizlik_uyar}, indirme_klasorleri[], baslangic{oturumda_baslat,dinlemeyi_baslat,arka_planda}, gorsel_nick "maskeli"|"gercek")`.
- `ayarlari_kaydet(yayincilar=None, proxy_kullan=None, proxy=None, tespit=None, dinleyici=None, bildirim=None, indirme_klasorleri=None, baslangic=None, gorsel_nick=None)` → `AyarSonucu`. Yeni bölümler arayüz ayarıdır, dinleyiciyi yeniden başlatmaz. (`gorsel_nick` config'te `gorsel.nick_maske` bool'una yazılır; backend-2 onu okur.)
- `tespit_onizleme(esikler, son_saat=None)` → `{"toplam": n, "yayincilar": {ad: n}}` (kaydetmeden; "bu eşikle X an"). Eşikler: `esik_bilgileri()`. Yeni dinleyici ayarları: `sessiz_bant_sn` (120), `yayin_bilgisi_sn` (60), `klip_izle` (true); tünel: `tunel.saglayici`, `tunel.saglik_sn`.
- `esik_bilgileri`, `esikleri_dogrula`, `tespit_ayarla`, `yayinci_dogrula/ekle/cikar` aynen.

## Dosyalar (data/durum/)
`dinleyici_durum.json` (5 sn), `dinleyici_pid.json`, `dinleyici.kilit`, `dinleyici_baslat.kilit`, `tunel_durum.json`, `tunel_tutucu.kilit`, `tunel_tutucu_pid.json`, `adres_onay.json`, `yayin_bilgisi.json`, `yayinlar.jsonl`, `olay_akisi.jsonl`. Önbellek: `data/onbellek/istatistik.json`, `data/onbellek/thumb/<ad>.jpg`. Gizli bilgi yok.

## Örnek
```python
from olayani import servis as sv
sv.tunel_baslat()                      # bir kez; dinleyiciden bağımsız
if not sv.durum_oku().calisiyor: sv.baslat()     # thread'de
d = sv.durum_oku()
if d.adres and d.adres.degisti: ...    # kırmızı bant → kullanıcı Kick'e yapıştırır → sv.adres_onaylandi()
ist = sv.istatistik_oku()              # kartlar, grafikler
for o in sv.olaylari_getir(): print(o.no, o.yayinci, sv.olay_dosya_durumu(o).uretiliyor)
```

## 12) Ağ / proxy (otomatik ağ geçidi)
- Proxy adresi tek yerden çözülür: `olayani/ag.py` `proxy_adresi(ayar=None) -> str|None`. `ag.proxy_otomatik: true` (varsayılan) iken adres = varsayılan ağ geçidi + `ag.proxy_port` (telefon hotspot IP'si değişse de kopmaz; ~30 sn önbellek, bağlantı hatasında anında tazelenir). Geçit bulunamazsa ya da `proxy_otomatik` kapalıysa elle girilen `ag.proxy` kullanılır. `proxy_kullan` kapalıysa None (doğrudan). Çalışan dinleyici/tünel yeniden başlatmadan yeni adrese geçer (Kick API oturumu her istekte, tünel aktarıcısı her yeni bağlantıda).
- `ag_gecidi_algila()` → `AgGecidi(gecit: str|None, proxy: str|None, ulasilabilir: bool, kaynak: "otomatik"|"elle"|None)`. Sudo'suz; proxy portuna ≤1,5 sn TCP yoklaması yapar (ağ iş parçacığından çağır, 1,5 sn'ye kadar bekleyebilir). `kaynak=None`: proxy kapalı ya da hiç adres yok.
- `Ayarlar.proxy_otomatik: bool` (True), `Ayarlar.proxy_port: int` (1080) — dataclass sonunda varsayılanlı alanlar. `ayarlari_kaydet(..., proxy_otomatik=None, proxy_port=None)`: port 1-65535 dışıysa `AyarHatasi` (alan `proxy_port`). Bu ikisi dinleyiciyi yeniden başlatmayı GEREKTİRMEZ (`yeniden_baslatma_gerekli` etkilenmez).
- `DinleyiciDurumu.proxy_adresi: str|None` — dinleyicinin o an kullandığı proxy (durum dosyasından, 5 sn'de bir); uyarı bandı/Ağ satırında "Proxy: http://10.29.255.240:1080" göstermek için. Dinleyici kapalıyken `ag_gecidi_algila().proxy` kullan.

## 13) Otomatik kesit (v2.1) — `olayani/kesit/` (ayrı süreç `python -m olayani.kesit_servisi`), `servis.py`'den erişilir
Sözleşme kaynağı: `docs/tasarim.md` §16.10 (adlar orası). Zamanlar unix sn (float), `None` yok (0 / "" / [] / {}). **Hepsi hızlı, diskten (ms), ağ yok → UI thread'inde çağrılabilir;** istisna: `motor_baslat` (~1 sn), `disk_kullanimi`, `eski_genis_sil` (THREAD). Hatalar `ServisHatasi`/`AyarHatasi` (Türkçe).
`tarih, no` yerine `Olay` nesnesi de verilebilir (ilk parametre Olay ise `no` atlanır).
**Süreç:** motor dinleyiciden bağımsızdır (`setsid`, flock `data/kesit/motor.kilit`, pid `data/kesit/motor_pid.json`, log `logs/kesit.log`). Arayüz açılışta `motor_baslat()` çağırır (çalışıyorsa dokunmaz); `dinle.py` da açılışta başlatır. Komutlar motora `data/kesit/komutlar/*.json` ile iletilir (motor kapalıysa bile kuyruğa yazılır, motor açılınca işlenir).

### Motor
- `motor_baslat()` → pid (zaten çalışıyorsa mevcut). `motor_durdur(zaman_asimi=20)` → bool (SIGTERM; kuyruk diskte kalır, açılışta devam). Takma adlar: `kesit_motoru_baslat/durdur/durum/devam`.
- `motor_durumu()` → `MotorDurumu(durum, neden, neden_metni, engel_bitis, ardisik_engel, bekleyen_sayi, bos_alan_bayt, internet_var, mesaj, pid, sonraki_deneme, aktif_is)`
  - `durum`: `calisiyor` (boşta/beklemede) | `iniyor` | `bekliyor_engel` (Kick engel verdi, 30 dk bekleme; `engel_bitis` dolu) | `duraklatildi` (`neden`: `engel3` = 3 üst üste engel, `kullanici` = elle, `disk`, `kota` = günlük indirme sınırı (`gunluk_sinir_mb`; "Devam et" o günün kotasını yok sayar), `ayar`) | `kapali` (süreç yok ya da durum dosyası 30 sn'den eski) | `hata` (`neden`: `arac_yok` yt-dlp/ffmpeg yok, `ag`).
  - `aktif_is`: `{tarih, no, yayinci, yuzde, hiz_bps, asama, kaynak}` ya da `{}`; `sonraki_deneme` en yakın bekleyen işin zamanı (0 = yok).
- `motor_devam()` → bool (engel/elle duraklatmayı kaldırır, ardışık engel sayacını sıfırlar; "Devam et" düğmesi). `motor_duraklat()` → bool (elle duraklat; iniyor olan iş biter, yenisi başlamaz).
- `kuyruk_ozeti()` (= `kesit_kuyrugu()`) → `KuyrukOzeti(aktif{tarih,no,yayinci,puan,durum,yuzde,hiz_bps,kalan_sn,asama} ya da {}, siradakiler[3] [{tarih,no,yayinci,puan,sira}], bekleyen_sayi, bugun_inen, bugun_basarisiz, bugun_boyut_bayt, saat_kullanim, saat_sinir, toplam_boyut_bayt, saatlik_kalan)`.

### Olay başına
- `kesit_durumu(tarih, no)` → `KesitDurumu`: `olay{tarih,no,yayinci}, durum` (`yok|kuyrukta|iniyor|isleniyor|hazir|basarisiz|engel|duraklatildi|vod_bekleniyor|kapali`; `yok` = kayıt yok, `kapali` = otomatik/yayıncı kapalı), `yuzde, hiz_bps, kalan_sn, sira` (kuyrukta 1,2,..; yoksa 0), `asama` (`dogrulaniyor|kapak|taslak|""`), `kaynak` (`dvr|vod|elle`; ytdlp yedeği de `vod`, canlı yedek `dvr`), `kalite` ("1080p60"), `alt_kalite` (bool), `kismi` (bool; yalnız canlı 30 sn'lik yedekten), `boyut_bayt, sure_sn, deneme, hata_kodu` (`engel|vod_yok|ag|dosya_bozuk|disk_dolu|bilinmiyor|""`), `hata_kisa` (≤24 kr.), `hata` (Türkçe tam), `sonraki_deneme, engel_bitis`, `pencere {kesit:{once_sn,sonra_sn,min_sure_sn,max_sure_sn,son_pay_sn}, genis:{once_sn,sonra_sn}}` (kesit.sonra_sn = EN GEÇ bitiş; gerçek bitiş `pencere_sonuc`ta), `pencere_sonuc` (YENİ, bkz. "Kesit penceresi" altında), `gercek_baslangic_ofseti` (sn; stream copy yüzünden istenenden kayma), `isaretler` (`{kesit:{olay_sn,tepki_sn}, genis:{...}, taslak:{olay_sn,tepki_sn,bolumler:[{ad,baslangic_sn,bitis_sn}]}}`; bilinmeyen 0 / []), `kapak_yol, kapak_kucuk_yol` (144x256 JPEG, yoksa ""), `klip_sayisi, klipler[]` (`KlipKaydi`), `dosyalar` (`{ad: ffprobe özeti}`), `guncelleme`.
  Dosya: `<olay klasörü>/kesit_durumu.json` (motor yazar; ek olarak `meta.json` içine `kesit` özeti birleştirilir).
- `kesit_ilerleme(tarih, no)` → `{durum, yuzde, hiz_bps, kalan_sn, asama, sira}` (hafif; 1 sn'de bir sorgulanabilir).
- `kesit_al(tarih, no, yeniden=False, on_pay_sn=None, son_pay_sn=None, min_sure_sn=None, max_sure_sn=None, genis_on_sn=None, genis_son_sn=None, genis=True, kesit=True)` (eski adlar kesit_once_sn/genis_once_sn/genis_sonra_sn hâlâ kabul edilir; kesit_sonra_sn yok sayılır) → `KesitSonucu2(girdi: bool, reddedildi_nedeni: ""|"engel"|"duraklatildi"|"saatlik_sinir"|"zaten_var", durum: KesitDurumu)`. Elle istek en öncelikli. `zaten_var`: kesit.mp4 var ve `yeniden=False`. `yeniden=True`: eski dosyalar `onceki/`ye yedeklenir, yenisi doğrulanınca konur. `engel/duraklatildi/saatlik_sinir` yine de kuyruğa alınır ama `girdi=False` ile bildirilir (açılınca sırası gelir; arayüz "sıraya alındı, X bekleniyor" der). Pencereler tek seferliktir.
- `kesit_toplu_al(liste[(tarih,no)], yeniden=False)` → `{eklenen: n, atlanan: n}`. `kesit_tekrar_dene(tarih, no)` (= `kesit_al(yeniden=False)` ama `basarisiz/engel` durumunu sıfırlar).
- `izleyici_klipleri(tarih, no)` → `[KlipKaydi(dosya, yol, kucuk_resim_yol, sure_sn, paylasan, paylasan_renk, paylasim_zamani, cozunurluk, boyut_bayt, durum[kuyrukta|iniyor|hazir|basarisiz|kapali], yuzde, hata_kisa, kick_url)]` (`klipler/klipler.json`'dan). `izleyici_klibi_tekrar(tarih, no, dosya)` → bool.
- `olay_dosya_durumu/olay_ayrinti` kalemleri artık `kesit_genis.mp4`, `kapak.jpg`, `klipler` (`adet`, `boyut`) da içerir (aynı biçim). `Olay` nesnesine eklendi: `kesit_durumu` (kısa sözlük `{durum, yuzde, sira, kalite, alt_kalite, hata_kisa, sonraki_deneme, engel_bitis}`) ve `kapak_kucuk_yol` (""); liste tek çağrıyla çizilir.
- `eski_genis_sil(gun=30, onay=True)` → `{silinen, bayt}` (yalnız `kesit_genis.mp4`; `onay=False` → silmeden aynı sayımı verir; THREAD). `disk_kullanimi()` → `{kesit_bayt, genis_bayt, klip_bayt, diger_bayt, bos_bayt, eski_genis_sayisi, eski_genis_bayt}` (THREAD, output/ taraması).

### Ayarlar
`kesit_ayarlari_oku()` → `{acik: True, yayincilar: {ad: bool}, on_pay_sn: 25, son_pay_sn: 5, min_sure_sn: 20, max_sure_sn: 45, genis_on_sn: 60, genis_son_sn: 30, isaret_esigi: 20, kalite: "en_yuksek|1080|720|480", saatlik_sinir: 20, hiz_siniri_kbps: 0, izleyici_klipleri: True, baslama_gecikmesi_sn: 10, gunluk_sinir_mb: 3000}` (config.yaml → `kesit:`; ruamel ile yorumlar korunur; motoru yeniden başlatmaz, bir sonraki işte etkili). `kesit_ayarlari_kaydet(**alanlar)` → aynı sözlük; geçersizde `AyarHatasi(.hatalar={alan: metin})`. `kesit_ayar_dogrula(ayarlar)` → `{alan: hata_metni}`. Aralıklar: on_pay_sn 5-120, son_pay_sn 0-30, min_sure_sn 5-60, max_sure_sn 10-120, genis_on_sn 5-180, genis_son_sn 3-120, isaret_esigi 1-1000, saatlik_sinir 1-120, hiz_siniri_kbps 0-100000, baslama_gecikmesi_sn 0-120 (indirme en erken olay + max(bu, genis_son_sn+9) sn'de başlar), gunluk_sinir_mb 100-1000000. Çapraz kurallar (hata anahtarı parantezde): min_sure_sn ≤ max_sure_sn (min_sure_sn); max_sure_sn ≥ on_pay_sn + son_pay_sn (max_sure_sn); genis_on_sn ≥ on_pay_sn (genis_on_sn); genis_on_sn + genis_son_sn ≥ max_sure_sn (genis_son_sn). Eski config.yaml (kesit_once_sn/genis_once_sn/genis_sonra_sn) okunurken yeni adlara çevrilir, kaydederken yeni adlar yazılır; eski adlar `kesit_ayarlari_kaydet`/`kesit_al`'a verilirse de çevrilir (kesit_sonra_sn atılır; artık sabit bitiş yok). `bildirim.kesit_hazir` (bool) `ayarlari_kaydet(bildirim={...})` ile.

### Kesit penceresi (2026-11-25) ve `pencere_sonuc`
- `kesit.mp4`: başlangıç = olay − `on_pay_sn`; bitiş = max(`chat_normal_an`, `tepki_an`, olay) + `son_pay_sn`; toplam süre [`min_sure_sn`, `max_sure_sn`]'e kırpılır. `kesit_genis.mp4` = olay − `genis_on_sn` → olay + `genis_son_sn` (kesit bitişi geniş pencereden taşarsa geniş uzatılır). İndirme tek: geniş pencerenin segmentleri bir kez iner, tepki + chat çözümlemesi bu yerel dosya/kayıttan yapılır, kesit.mp4 AYNI yerel segmentlerden kesilir (ikinci indirme yok). Başlama = olay + max(`baslama_gecikmesi_sn`, `genis_son_sn` + 9) sn (VOD ~9 sn geride; varsayılan max(10, 30+9) = 39 sn). Canlı DVR yedeği (~30 sn pencere) geniş_on_sn=60 ile fiilen devre dışıdır; yalnız son çare. Başarısız/iptal işte `kesit*.yeni.mp4` artıkları silinir; yt-dlp zaman aşımında süreç grubu öldürülür; her izleyici klibi saatlik sayaca ayrıca yazılır.
- `chat_normal_an` (`olayani/tespit.py: normale_donus(yayinci, an)`): tespitle aynı yumuşatma (`pencere_sn` = 10 sn'lik kayan hız) ve taban (olaydan `pencere_sn` önce geriye `taban_dk` dk ortalaması, en az `taban_alt_sinir`). Eşik = taban + max(sapma, 0,25 × taban). Olaydan sonraki 60 sn içindeki tepe hızdan sonra hız eşiğin altına inip 5 sn orada kalırsa o an (yumuşatma gecikmesi için pencerenin yarısı kadar geri çekilmiş). Son kayıtlı mesajdan sonrası "bilinmiyor" sayılır (0 mesaj değil; sahte dönüş üretilmez). Pencere sonuna (olay + `genis_son_sn`) kadar dönmezse ya da dönüş pencere dışına düşerse (`chat:donmedi` / `chat:pencere_disi`) bitiş = en uzun kesit ve `bitis_nedeni = "chat_donmedi"` (arayüz: "chat hâlâ yoğundu, en uzun kesit alındı"). Kayıt hiç yoksa (`chat:veri_yok`) yedek: olay + 10 sn, `bitis_nedeni = "yedek"`.
- `tepki_an`: geniş dosyanın sesinde, [olay − `on_pay_sn`, olay + 20 sn] aralığında `medya.tepki.enerji_serisi` + `tepki_bul` ile en yüksek/ani 1,5 sn'nin tepesi; çevresine göre artış < 3 dB ise "tepki yok" (`tepki:tepki_belirgin_degil`), ses yoksa `tepki:ses_yok...`. Tepki olaydan ÖNCE olabilir (negatif sn); bitiş yine en az olay + son_pay olur.
- `KesitDurumu.pencere_sonuc` (= `kesit_durumu.json["pencere_sonuc"]` = `meta.json["kesit"]["pencere_sonuc"]`; kesit henüz inmediyse / eski kesitlerde `{}`): `{kesit_baslangic_sn (olaya göre, örn. -25), kesit_bitis_sn (örn. +20), kesit_baslangic_epoch, kesit_bitis_epoch (istenen; gerçek başlangıç keyframe nedeniyle `gercek_baslangic_ofseti` kadar kayar), bitis_nedeni: "chat_normal"|"tepki"|"min_sure"|"max_sure"|"chat_donmedi"|"yedek", chat_normal_an_sn, chat_normal_an_epoch, tepki_an_sn, tepki_an_epoch, notlar: ["chat:donmedi", "tepki:tepki_belirgin_degil", ...]}`. Bulunamayan değerin anahtarı YOKTUR (`.get`). `yedek` = chat de tepki de bulunamadı ya da yalnız yedek (olay+10) kazandı. Stream copy yüzünden gerçek süre ±~2 sn sapabilir (ör. 45 sn istek → 46,9 sn dosya).
- Eski olay klasörleri yeniden kesilmez; "yeniden kes" yalnız `kesit_al(..., yeniden=True)` ile elle (eski dosyalar `onceki/`ye gider).

### "Asıl an burada" işaretleri — `olayani/an_isaret.py` (servis.py'den de erişilir)
Dosya: `data/an_isaretleri.jsonl` (satır başına JSON, kilitli ekleme, bozuk satırlar okunurken atlanır). `olay_id` = meta.json'daki `olay_id` (örn. `"rraenee_2026-11-23_21-30-44"`); `Olay` nesnesi (`.olay_id`) ya da `(tarih, no)` de verilebilir. Hepsi hızlı (ms, UI thread).
- `an_isaretle(olay_id, dosya, video_sn)` → `{zaman (ISO, yazılış), olay_id, yayinci, sicrama_an (epoch), isaret_an (epoch = dosyanın başlangıç epoch'u + video_sn), fark_sn (= sicrama_an − isaret_an; POZİTİF = asıl an sıçramadan ÖNCE, negatif = sonra), dosya, video_sn}`. `dosya`: `"kesit"` | `"kesit_genis"`; `video_sn` 0-3600 (oynatıcı konumu). Dosyanın başlangıç epoch'u kesit_durumu.json'daki gerçek (keyframe) başlangıçtır (`gercek_bas_kesit/_genis`); eski kesitlerde `pencere.once_sn`'den. kesit_durumu.json yoksa, `kaynak` boşsa ya da `elle` ise ya da başlangıç bilgisi hiç yoksa → `ServisHatasi` (varsayım yok). `olay_id` ayrıca `"tarih/no"` ya da `(tarih, no)` olabilir. Olay klasörü yoksa / dosya adı yanlışsa / konum geçersizse `ServisHatasi`.
- Aynı olaya yeni işaret → en son satır geçerlidir (eski satırlar dosyada kalır).
- `an_isareti_sil(olay_id)` → bool (geçerli işaret vardı mı). Geri alma: dosyaya `{zaman, olay_id, silindi: true}` satırı eklenir; o olayın önceki bütün işaretleri geçersiz olur.
- `an_isaretleri(olay_id=None, yayinci=None)` → `[kayıt, ...]` (olay başına yalnız geçerli son işaret; eskiden yeniye; yoksa `[]`). Süzgeçler: `olay_id` (str ya da Olay), `yayinci` (slug).
- `onerilen_on_pay(yayinci)` → `{isaret_sayisi: int, esik: int (= ayar isaret_esigi), onerilen_sn: int | None (isaret_sayisi < esik ise None), medyan_fark_sn: float (işaret yoksa 0.0)}`. Öneri = yuvarla(P80(fark_sn) + 5), [10, 60] arasına kırpılır. Otomatik UYGULANMAZ; Ayarlar → Kesit'te "öneri: 32 sn" gösterilip kullanıcı `kesit_ayarlari_kaydet(on_pay_sn=...)` ile uygular.

### Bildirim akışı
`kesit_bildirimleri(konum=0)` → `(kayitlar, yeni_konum)` (`olay_akisi_oku` gibi artımlı; dosya `data/kesit/bildirimler.jsonl`). Kayıt: `{zaman, tur, tarih, no, yayinci, baslik, metin, ...}`; `tur`: `kesit_degisti` (`durum, yuzde`; durum değişince ve ≥%10 adımla, en çok 1/sn), `kesit_hazir` ("#006 hazır — taslak hazır"), `kesit_basarisiz` (`hata_kodu, hata_kisa`), `motor_degisti` (`durum, neden`). Masaüstü bildirimi (`notify-send`, tıklayınca `uygulama.py --olay <tarih>/<no>`) motor tarafından gönderilir (`bildirim.kesit_hazir` kapalıysa gönderilmez; akışa yine yazılır).

### Dosyalar (data/kesit/)
`kuyruk.json` (kalıcı iş listesi), `motor_durum.json` (2-5 sn), `gecmis.jsonl` (saatlik sınır + istatistik), `bildirimler.jsonl`, `komutlar/`, `motor.kilit`, `motor_pid.json`. Olay klasöründe: `kesit.mp4`, `kesit_genis.mp4`, `kapak.jpg`, `kapak_kucuk.jpg`, `kesit_durumu.json`, `klipler/izleyici_NN.mp4` + `klipler.json`, `.kesit_gecici/` (iş bitince silinir).
**Kurallar:** saatte ≤20 indirme; istekler arası ≥1 sn; 403/429/Cloudflare → 30 dk bekle; 3 üst üste engel → `duraklatildi/engel3` + masaüstü bildirimi; en yüksek kalite, 2 başarısızlıktan sonra bir alt kalite (`alt_kalite=true`). Kaynak sırası: VOD (kendi segment indirici, PDT ile) → yt-dlp bölüm indirme → (yalnız yayın canlıysa) canlı DVR son ~30 sn, `kismi=true`. Yayın bitmiş ve VOD yoksa `vod_bekleniyor` (10 dk'da bir, 24 saate kadar).

**Güvenlik notları (imza değişmedi):** proxy açıkken adres bulunamazsa hiçbir ağ çağrısı doğrudan çıkmaz (`ag.ProxyYok`, ağ hatası olarak görünür); segment ≤50 MB, MPEG-TS bayt denetimi, boş disk <2 GB'da indirme durur (`hata_kodu=disk_dolu`); `izleyici_klibi_tekrar` dosya adı yalnız `izleyici_NN.mp4` olabilir (aksi False); pencere değerleri 0-600 sayı olmalı, değilse yok sayılır.

## 14) Canlı önizleme (v2.2) — `olayani/onizleme.py`, `servis.py`'den `onizleme_*` adlarıyla
Qt'siz. Arayüz sürecinde iş parçacığı olarak çalışır (`onizleme_baslat()` bir kez). Video DİSKE YAZILMAZ (yalnız kanal başına 1 JPEG).
Zamanlar unix sn (float, Kick/sunucu saati). Ağsız geliştirme/test: `onizleme_baslat(sahte=True)` ya da ortam `ONIZLEME_SAHTE=1`
(kare = renkli sahte JPEG, adres = `av://lavfi:testsrc2=...` mpv'nin oynatabildiği test kaynağı, PDT 6 sn geride, chat = 0,7 sn'de bir sahte mesaj; `onizleme_sahte_canli([...])` hangi kanal canlı).
**Ayar (config.yaml `onizleme:`)** — tasarım §17.7'deki `acik/kart_sn/gunluk_mb` yerine KARAR adları geçerli:
`onizleme_ayar_oku()` -> `{kart_sikligi_sn: 6 (4/6/10/15/60), detay_video: True, kapali: False, gunluk_sinir_mb: None (None = sınırsız)}`;
`onizleme_ayar_dogrula(d)` -> `(temiz, hatalar{alan: Türkçe})`; `onizleme_ayar_kaydet(**alan)` -> `{kaydedildi, degisenler, ayar}` (geçersizse `AyarHatasi.hatalar`; anında geçerli, olay `ayar_degisti`). `gunluk_sinir_mb` 10-100000 ya da None/0.
**Sayaç** (`data/onizleme_kullanim.json`, gece 00:00 Türkiye sıfırlanır; sayım = yerel vekilde TLS dahil indirilen bayt: kart + yt-dlp + mpv):
`onizleme_kullanim()` -> `{tarih, bugun_bayt, bugun_kart_bayt, bugun_video_bayt, bugun_mb, gunluk_sinir_bayt (0=sınırsız), sinir_mb, doldu, durdu}`.
`onizleme_tahmin(canli_sayisi, kart_sn=None)` -> `{kart_mb_saat, detay_mb_saat (324), sinirla_kalan_sn (0=sınırsız)}` (kare başı ~38-43 KB ölçüldü). Sınır dolunca kart + video durur (vekil 503), chat/kesit etkilenmez.
`onizleme_bayt_bildir(kanal, bayt)` -> hep False (gerek yok; mpv'yi `onizleme_mpv_secenekleri()["http-proxy"]` ile kullanırsan bayt otomatik sayılır).
**Kart:** `kart_kare(kanal)` -> `{yol (jpg 284x160 ya da ""), zaman, yeni (son çağrıdan beri yeni kare), canli, son_kapak_yol, son_yayin_bitis}`. `onizleme_gorunur(bool)` (False = 60 sn). `onizleme_detay_acik(kanal | "")` (açıkken o kanalın kartı durur, chat akışı başlar, adres ön-hazırlanır). Yalnız canlı kanallar (yayin_bilgisi_yenile çalışmalı), kesit motoru `iniyor` iken kart çekilmez.
**Video:** `onizleme_adresi(kanal)` ENGELLEYEBİLİR (ilk çağrı yt-dlp ~3-30 sn; iş parçacığından çağır). -> `{url (360p medya playlist), gecerli_bitis, pdt_ilk, pts_pdt_farki, saat_farki_sn, hedef_sn, sahte, mpv}`; hata = `RuntimeError(Türkçe)`.
`onizleme_mpv_secenekleri()` -> mpv seçenekleri (profile=low-latency, cache=no, demuxer-lavf-o=live_start_index=-1, rebase-start-time=no, http-proxy=127.0.0.1 vekil, ...). ZORUNLU: `rebase-start-time=no` (time-pos mutlak PTS olur) ve `http-proxy` (sayaç + izin). Adres ~8 dk'da tazelenir (olay `adres_degisti`); oynatma sürüyorsa loadfile gerekmez, yalnız oynatma düşerse yeni `onizleme_adresi` ile `loadfile`.
**Konum/gecikme:** arayüz 1 sn'de bir `onizleme_konum(kanal, time_pos)` çağırır -> `{gecerli, oynatilan_pdt, canli_geride_sn, en_dusuk_geride_sn, atla, geride_ham_sn, chat_kaymasi_sn, chat_gecikmesi_sn}`. `atla=True` (geride > oturumdaki en düşük + 4 sn) olunca `loadfile` ile canlı uca git ve `onizleme_canliya_atlandi(kanal)` çağır (olay `canliya_atlandi`). `gecerli=False` = eşleme tutmuyor (gösterme/atlama). `canli_geride_sn(kanal)`, `chat_kaymasi_sn(kanal)` son değerleri verir.
**Hizalı chat:** `onizleme_chat_al(kanal, en_fazla=500)` -> yeni gelen `chat.ChatMesaj` listesi (tek tek, `zaman` = Kick created_at). Arayüz mesajı `oynatilan_pdt >= mesaj.zaman` olunca gösterir (tamponlar). Webhook gecikmesi ~1,5 sn (`chat_gecikmesi_sn`); video bundan az geride ise `chat_kaymasi_sn` > 0 (chat videodan geç).
**Durum:** `onizleme_durumu(kanal)` -> `{durum: calisiyor|kapali|detay_kapali|sinir_doldu|hata|cevrimdisi, mesaj, kesit_iniyor, kart_aralik_sn, detay_kanal}`.
**Sinyal:** `onizleme_olaylari(imlec=0)` -> `(liste, yeni_imlec)`; her olay `{no, tur, zaman, ...}`; türler `kullanim_degisti` (<=5 sn'de bir), `sinir_doldu` (günde 1), `kart_kare_hazir{kanal,yol,zaman}`, `adres_degisti{kanal}`, `canliya_atlandi`, `durum_degisti`, `ayar_degisti`. Ya da `onizleme_dinle(fonksiyon)` (iş parçacığında çağrılır; Qt'de queued sinyale çevir).
**Güvenlik/öncelik:** hata -> yalnız `logs/onizleme.log` + durum; 403/429 -> o kanal 30 dk geri çekilir (kesit sayacından ayrı); kanal başına <=1 playlist/4 sn; izinli alan: kick.com, playlist./hls./playback.live-video.net (tam alan ya da alt alan, https:443); proxy_kullan açık ve proxy yoksa doğrudan bağlanmaz.
**Güvenlik düzeltmeleri (v2.2.1):** hata metinleri `onizleme.metni_temizle(s)` ile temizlenir (URL -> `<url>`, token/JWT/uzun anahtar -> `<gizli>`); arayüz kendi log/hata metinlerinde de bunu kullanmalı. `onizleme.url_izinli(url)` (https:443 + izinli alan) dışa açıktır. `onizleme_adresi` hataları ham istisna değil temizlenmiş `RuntimeError`'dur. `onizleme_mpv_secenekleri()` sertleştirildi: config=no, load-unsafe-playlists=no, input-ipc-server boş, input-conf=/dev/null, osc=no, osd-level=0, load-scripts=no, ytdl=no, `demuxer-lavf-o`/`stream-lavf-o` içinde `protocol_whitelist=https,tls,tcp,crypto,http` (file/data yok; yerelde doğrulandı: playlist içindeki file:// reddedilir); boş değerli anahtarları (input-ipc-server) python-mpv'ye vermeden atla. Sahte modda beyaz liste eklenmez. Yerel vekil: tünel boşta zaman aşımı 60 sn, eşzamanlı <=64, proxy kapalıyken özel/loopback/link-local IP'ye çözülen alan reddedilir (403).
**Ölçüm günlüğü (logs/onizleme.log, varsayılan açık):** detay videosu açıkken 10 sn'de bir tek satır (URL/jeton `metni_temizle`'den geçer):
`OZET kanal=rraenee pdt=1795595858.1 geride=5.0 ham=5.0 en_dusuk=5.0 chat_kayma=-2.0 chat_kayma_tahmin=0.0 chat_gecikme=1.0 saat_farki=0.0 gecerli=1 kart_mb=0.00 video_mb=0.00 atlama=0`; kart döngüsü dakikada bir `KART kanal=<ad> kare=<n> kb=<kb>`. `chat_kayma` = arayüzün bildirdiği değer: `onizleme_konum(kanal, time_pos, chat_zamani=<ekranda görünen en yeni chat satırının created_at'i>)` sonuca `gosterilen_kayma_sn = oynatilan_pdt - chat_zamani` ekler (+ = chat videodan geride); bildirilmezse `-`, `chat_kayma_tahmin` sunucu tahminidir. Ölçüm betiği: `python3 /tmp/claude-1000/-home-birdost-Desktop-PROJELER-Olay-Ani-otomasyon/d8d4ca23-428e-48fa-8e2c-2605f571e76e/scratchpad/olcum10dk.py` (10 dk ya da Ctrl+C).
**`onizleme_adresi(kanal, zorla=False)`:** `zorla=True` ise `detay_video=False` olsa bile adres verir (Yayıncı Detay'daki tek seferlik [Videoyu aç]); önizleme tamamen kapalıysa (`kapali=True`) ya da günlük sınır dolduysa `zorla` etkisizdir, yine `RuntimeError`. Veri sayacı aynen işler.


## 15) Ekonomi / bellek bekçisi / donanım çözme (backend-1, 2026-11-25)
- **`onizleme_mpv_secenekleri()`** artık `hwdec="vaapi-copy,nvdec-copy,no"`, `vd-lavc-threads=2`, `video-sync=audio` da verir (sahte modda hwdec yok). Ölçüm (libmpv OpenGL render API, Wayland, RTX 4050 + Intel iGPU): sıfır-kopya `vaapi`/`nvdec` bu bağlamda ÇALIŞMAZ (`hwdec-current=no`); `vaapi-copy` çalışır (Intel iGPU, dGPU'yu uyandırmaz, RSS düşük), `nvdec-copy` çalışır (+~170 MB RSS CUDA bağlamı), `auto-safe` nvdec-copy seçer. Sıra bu yüzden vaapi-copy -> nvdec-copy -> yazılım. `arayuz/ortak/canli_video.py` zaten `sec.setdefault("hwdec","no")` yaptığı için seçeneği olduğu gibi kullanır; ek olarak oynama başlayınca `onizleme_hwdec_bildir(m.hwdec_current)` çağrılması önerilir (log: `mpv çözme: hwdec-current=vaapi-copy`). Qt uygulamasında `locale.setlocale(locale.LC_NUMERIC, "C")` QApplication'dan SONRA çağrılmalı (yoksa libmpv çöker).
- **Bellek bekçisi** (`olayani/onizleme.py`, Qt'siz, 10 sn'de bir `/proc/self/status` VmRSS): RSS > `onizleme.bekci_mb` (varsayılan 1024, geçerli 256-32768; `onizleme_ayar_kaydet(bekci_mb=...)`) ise kartlar + detay video durur; chat ve kesit etkilenmez; ayar dosyası değişmez; kendiliğinden yeniden AÇILMAZ.
  - `onizleme_bekci_durumu()` -> `{durdu: bool, rss_mb: float, esik_mb: float, zaman: float}` (zaman = durdurulma/yeniden açılma epoch'u). `onizleme_durumu(kanal)` içinde de `"bekci"` anahtarı olarak gelir; bekçi durdurduysa `durum == "bekci_durdu"` (mesaj Türkçe). `onizleme_adresi` bu durumda `RuntimeError("Uygulama çok bellek kullandığı için ...")` verir -> arayüz videoyu tamamen bırakmalı.
  - `onizleme_bekci_yeniden_ac()` -> aynı sözlük (durdu=False). RSS hâlâ eşik üstündeyse en geç 10 sn sonra yine durur.
  - Olay kuyruğu (`onizleme_olaylari`): `bekci_durdurdu {rss_mb, esik_mb}`, `bekci_acildi`. Frontend: uyarı bandı + [Önizlemeyi aç] düğmesi.
- Kart karesi: ffmpeg `-threads 1 -filter_threads 1` + nice 15 + ionice idle (`medya.arac.oncelik_oneki`), donanım hızlandırma yok. Kesit servisi süreci nice 10 + ionice idle; yt-dlp/ffmpeg çocukları ayrıca `oncelik_oneki` ile; PDF/yorum işçi iş parçacığı nice 10 (`olayani/oncelik.py`); `kesit_isle` süreci nice 10. Dinleyici/webhook önceliği değişmedi.


## Profil fotoğrafı
- `yayinci_avatar(ad) -> str`: yerel avatar dosya yolu (webp/png/jpg) ya da `""`. Ağ yok, ucuz; `YayinciOzet.avatar_yol` ile aynı.
- Kaynak: resmi `GET /public/v1/users?id=` (profile_picture); dinleyicinin yayın bilgisi döngüsünde (dinle.py, olayani/avatar.py), günde en çok 1 kez, tek istek. Değişince arayüz dosyayı yeniden okumalı (yol aynı kalır, uzantı değişebilir).


## 16) olayani/analiz/ (video değeri puanı; backend-2, 2026-11-26)
- `vod_ses.vod_bilgi(vod_url)` -> `{baslangic_unix, sure, baslik, formatlar}`; geçersiz adres `kaynak.Gecici`.
- `vod_ses.ses_indir(vod_url, bas_sn, bit_sn, hedef, iptal=lambda: False)` -> VOD'dan yalnız aralığın sesini (en düşük video varyantından, `-vn -c:a copy`) `hedef`e yazar.
- `ses_sinyal.saniyelik(yol, bas_sn=0.0, sure_sn=None, taban_sn=120)` -> saniyelik ses enerjisi/özellikleri (yerel taban göre).
- `ses_sinyal.adaylar(oz, n=10, soguma_sn=30, pencere=(-5, 3))` -> en güçlü ses anı adayları (soğumalı).
- `ses_sinyal.ozet(yol, bas_sn=0.0, sure_sn=None, n=10)` -> saniyelik + adaylar tek çağrıda.
- `chat_sinyal.tepki_ozellikleri(mesajlar)` -> tepki adetleri/oranları (gülme, şok, klavye, emote, klip, rutin).
- `chat_sinyal.puanla(mesajlar, sure_sn, normal_hiz=None)` -> `{bilesen: {hiz, gulme, sok, klavye, buyuk, emote, ortak_tepki, klip, rutin}, ham}` değerler 0-1.
- `chat_sinyal.normal_hiz(yayinci, t, geri_dk=10)` -> yayıncının o andan önceki normal mesaj hızı (diskteki chat kaydından).
- `chat_sinyal.pencere_sinyali(yayinci, t, once=25, sonra=10)` -> pencere için `puanla` sonucu (kayıttan).
- `puan.agirliklar()` -> bileşen ağırlıkları (etiketlerden ayarlanmış olabilir).
- `puan.bilesenler(chat=None, ses=None, transkript=None, llm=None)` -> birleşik 0-1 bileşen sözlüğü.
- `puan.puan(chat=None, ses=None, transkript=None, llm=None, agirlik=None)` -> dict `{puan: 0-100 float, bilesen: {ad: 0-1|None}, gerekce: str}` (hiç sinyal yoksa puan 0).
- **Yerel modeller (B3, ayar: config.yaml `analiz.modeller/whisper/llm`; modeller `data/modeller/`, git dışı):**
- `modeller.hepsini_kur(log=print, pip=True)` -> `{pip, llama_cpp:{dosya:'indi'|'atlandi'}, whisper:{...}, gemma:{...}}`; tek komut: `ionice -c3 nice -n19 .venv/bin/python modelleri_kur.py`. Kaldığı yerden devam eder (HTTP Range, `.part`), hız sınırı `indirme_hiz_kbs` (600), kesit motoru aktif indirirken duraklar (`motor_durumu().aktif_is`), iki kez çalıştırınca ağ kullanmaz (`.tamam`).
- `modeller.durum()` -> `{pip, whisper, gemma, llama_cpp: bool, dizin: str}` (ağsız). `modeller.yol(ad)` -> Path | None. `modeller.indir(url, hedef, boyut, sha256, hiz_bps, duraklat, log)` -> `'indi'|'atlandi'`; hata `IndirmeHatasi`.
- `transkript.yukle(hesap=None, cihaz='cuda')` -> WhisperModel; `transkript.cozumle(model, ses_yolu, baslangic_sn=0)` -> `[{bas, bit, metin}]` (VOD saniyesi); `transkript.metne_cevir(seg)` / `yaz(seg, hedef)` -> `[H:MM:SS] metin` satırları; `transkript.bosalt(model)`.
- `llm.Sunucu()` (`baslat()` -> açılış sn, `durdur()`, `with`), llama-server yalnız 127.0.0.1, nice/ionice. `llm.degerlendir(sunucu, transkript, chat_ozeti=None)` -> `({ilginc: 0-100, neden, tam_saniye (VOD başından sn), kanca}, {sure_sn, girdi_token, cikti_token, token_sn, girdi_token_sn})`.
- `olcum.py`: altın örnek ölçümü (`python -m olayani.analiz.olcum [whisper|llm]`).

## 17) Ağ çıkışı (olayani/ag.py; backend-2, 2026-11-26)
- config.yaml `ag.mod`: `otomatik` (varsayılan) | `dogrudan` | `proxy:<adres>`; `ag.ek_adresler: []`. `mod` yoksa eski anahtar: `proxy_kullan` false -> doğrudan, true -> otomatik (proxy_otomatik=false + proxy -> sabit adres). `mod` varsa `proxy_kullan` yok sayılır; `ayarlari_kaydet(proxy_kullan=...)` `mod`u da eşitler.
- Otomatik aday sırası: doğrudan, Clash `127.0.0.1:7897`, ağ geçidi:`proxy_port`(1080), eski `10.29.255.240:1080`, `ek_adresler`. Her aday 4 sn zaman aşımıyla `https://api.kick.com/` isteğiyle denenir (ortam proxy değişkenleri yok sayılır); ilk çalışan seçilir, önbelleklenir. Bağlantı hatası (`ag.tazele()`; `ProxyOturum` otomatik çağırır) ya da varsayılan rota arayüzü/geçidi değişince yeniden seçim (en fazla 30 sn'de bir). Seçim değişince log'a tek satır (`olayani.ag: ağ çıkışı: ...`).
- `ag.proxy_adresi()` -> `'http://host:port'` | None (doğrudan). `ag.durum()` / `servis.ag_secimi()` -> `{mod, secili: dogrudan|clash|telefon|eski_telefon|ek|proxy|yok, adres, etiket}`; etiket üst çubuk için: `Ağ: doğrudan` / `Ağ: Clash` / `Ağ: telefon` / `Ağ: proxy` / `Ağ: yok`. İlk çağrı 0-16 sn sürebilir (arayüz iş parçacığında çağır), sonra önbellekli.
- `dinleyici_durumu()` içinde yeni alanlar: `ag_secili`, `ag_etiketi` (dinleyicinin seçimi; çalışmıyorsa None -> `ag_secimi()` kullan). `ag_durumu` hâlâ `dogrudan|proxy|yok`; `proxy_adresi` artık yalnız gerçekten proxy kullanılıyorsa dolu.
- Kullananlar: kick_api/avatar/yayın bilgisi (ag.oturum), kesit kaynak (yt-dlp `proxy` ya da yok), VOD ses, önizleme vekili, modelleri_kur (her denemede yeniden seçer; ağ hatasında bağlantı gelene dek sürer), pip.
- Tünel (cloudflared + tunel_aktarici) `ag.proxy_adresi()`'ni okur: doğrudan seçiliyse aktarıcısız, proxy seçiliyse CONNECT aktarıcıyla gider; tünel kodu değiştirilmedi.
