# arayuz/ — yapı ve ortak API (frontend-1 yazdı; F2 bunun üstüne kurar)

Çalıştırma: `python uygulama.py (venv içinden) [--tepside] [--taklit]`. Deneme: `OLAYANI_KOK=<kopya kök> QT_QPA_PLATFORM=offscreen`.
`--taklit` / `OLAYANI_TAKLIT=1` sadece geliştirme içindir (arayuz/taklit.py, servis dataclass'larını döner); varsayılan GERÇEK servis.

## Dosyalar (sahip)
- `ortak/tema.py` F1 — TEK renk/ölçü/yazı kaynağı. `T.ZEMIN, T.KART, T.YAZI2, T.SARI, T.MARKA_DUGME, T.CANLI, T.HATA_ZEMIN…`, `T.S1..S7`, `T.R_KART…`,
  `T.rgba(hex, a)` (QSS), `T.renk_a(hex, a)` (QColor), `T.tip("govde_k")` (QFont), `T.tip_qss("kucuk")` (QSS metni), `T.font(px, agirlik, mono)`, `T.nick_rengi(hex)`, `T.qss()`.
- `ortak/bicim.py` F1 — `sayi, kat, yuzde, kisa_sayi, sure, vod, sayac, saat, goreli, goreli_sn, kisalt, bas_harf, gosterim_adi(slug)`.
- `ortak/ikon.py` + `ikonlar/*.svg` (Lucide, tasarım §1.4 listesinin tamamı) + `ikonlar/rozet/*.svg` — `ikon("zap", 16, renk)->QIcon`, `piksel(ad, boyut, renk)->QPixmap`, `rozet_piksel(tur, boyut)`.
- `ortak/bilesenler.py` F1 — `Dugme(metin, tur, ikon, boyut, ipucu)` (+`yukleniyor(bool)`, `metin_ata`, `ikon_ata`), `Rozet(metin, tur)` (+`ayarla`), `Kart(tiklanabilir)`,
  `SayacKutusu(baslik, deger, alt, ton)`, `Cip`, `Segment([...])`, `Avatar`, `Ayirac`, `Elide(metin, orta=False)`, `etiket(metin, tip, renk, elide)`, `ikon_etiketi`,
  `NickRenkli`, `RozetSimgesi`, `EmotePili`, `ChatSatiri` (ölçü+çizim motoru), `ChatAkisi`, `onay_sor(parent, baslik, metin, sag, sol, tehlikeli)`.
  NOT: `Dugme/Cip/Elide` adları bilesenler2'de de var; kendi dosyanızda hangisini import ettiğinize dikkat (iki dosya birbirinden bağımsız çalışır).
- `ortak/grafik.py` F1 — `HizGrafigi(mod)` mod: `mini|buyuk|olay|saatlik`. `veri_ata(x_unix[], y_msj_dk[], normal)`, `olaylari_ata([{no,tarih,zaman,puan,etiket,saat,metin}])`,
  `olay_penceresi_ata(t_olay, once=25, sonra=10)`, `yayin_yok_ata([(t0,t1)])`, `saatlik_ata([24])`; sinyal `olay_tiklandi(dict)`. F2 olay grafiği: `mod="olay"`.
- `ortak/kartlar.py` F1 — `Sayfa` (sayfa tabanı), `MiniOlayKarti(olay)`, `YayinciKarti(slug, depo)`, `bolum_basligi(metin, sag)`, `dosya_durumlari(olay)`.
- `ortak/calisanlar.py` F1 — `arka_plan(fn, *args, ok=cb, hata=cb)` (sonuç ana thread'de), `hata_metni(e)`.
- `depo.py` F1 — servis adaptörü (aşağıda). `taklit.py` F1 — geliştirme taklidi. `giris.py` F1 — tek örnek, tema, `--tepside`. `uygulama.py` (kök) → `giris.main`.
- `pencere.py` F1 — `AnaPencere`. `ekranlar/ana_ekran.py`, `ekranlar/yayinci_detay.py` F1.
- F2: `ekranlar/olaylar.py, olay_detay.py, ayarlar.py, bant.py, bildirim.py, klip_eslestir.py`, `ortak/bilesenler2.py` (+ kendi yardımcıları).

## F2 sayfaları için sözleşme (pencere.py bunları ARAR; yoksa yer tutucu gösterir)
| Modül | Sınıf | Kurucu |
|---|---|---|
| `ekranlar/olaylar.py` | `OlaylarSayfasi` | `(depo, pencere)` |
| `ekranlar/olay_detay.py` | `OlayDetaySayfasi` | `(depo, pencere)` |
| `ekranlar/ayarlar.py` | `AyarlarSayfasi` | `(depo, pencere)` |
| `ekranlar/bant.py` | `UyariBandi` | `(depo, pencere)` — `pencere.ust_katman`a (ortak/ust_katman.py: yerleşime girmeyen yüzen kart, 5 sn kararlılık, 10 dk tekrar yok, küçültülebilir) eklenir |
| `ekranlar/bildirim.py` | `BildirimMerkezi` | `(depo, pencere)`; `toast(tur, baslik, metin, eylemler)`, `cekmeceyi_ac()`, sinyal `okunmamis_degisti(int)` |
Sayfa: `ortak.kartlar.Sayfa`'dan türet (içerik ≤1800 px ortalı, kenar 24/32, `self.kok` QVBoxLayout, `self.sinif` 'S'|'M'|'L', `sinif_degisti`).
Kancalar (hepsi isteğe bağlı): `baslik()->str` (üst çubuk), `yol()->[str]` (doluysa geri oku + "baslik › yol" gösterilir), `ac(**param)` (her gezinişte),
`gorundu()`, `gizlendi()`.

## Gezinme
`pencere.gezin(hedef, **param)`: `"ana"` · `"olaylar"` (yayinci=, etiket=) · `"olay_detay"` (olay=Olay | tarih=, no=) · `"olay"` (= olay_detay) · `"yayinci"` (ad=, an_no=) · `"ayarlar"` (bolum=).
Kısayollar: `pencere.olay_ac(olay)`, `olaya_git(tarih, no)`, `yayinciya_git(ad)`, `geri_git()`, `toast(tur, baslik, metin, eylemler)`, `bildirimleri_ac()`,
`dugme_dinleme(boyut)` (Dinlemeyi Başlat/Durdur düğmesi; durdurma onaylı, durumu kendi izler), `dinleme_degistir()`.
Geçmiş yığını Alt+← ile geri döner. Menüde Olay Detay için "Olaylar" seçili görünür.

## Depo (`pencere.depo`) — ekranlar servisi doğrudan çağırmaz
Alanlar: `durum` (DinleyiciDurumu, 2,5 sn), `ist` (Istatistik, 6 sn), `yayin` ({slug: YayinBilgisi}), `olaylar` (Olay, yeni→eski, son 3 gün; 8 sn), `bildirimler`, `yayincilar` ([slug]), `ilk_durum/ilk_ist`, `islemde` ({"baslat":bool}).
Sinyaller: `durum_degisti, istatistik_degisti, yayin_degisti, olaylar_degisti, yeni_bildirim, yeni_olay, bildirimler_degisti, yayincilar_degisti, baglanti_sorunu(str), islem_bitti(ad, ok, mesaj), chat_ilk(slug, [mesaj]), chat_yeni(slug, [mesaj])`.
Okuma yardımcıları: `yd(slug)` (canlı sayaç), `yi(slug)` (YayinciOzet, diskten), `yb(slug)`, `canli_mi`, `dinleyici_calisiyor()`, `olaylar_of(slug)`, `bugun_olaylar()`, `olay_bul(tarih, no)`,
`mesaj_dk(slug)`, `toplam_mesaj_dk()`, `hiz_serisi(slug, '30dk'|'2sa'|'bugun') -> (x_unix[], msj_dk[], normal)`, `normal_dk`, `saatlik(slug)`, `yayin_araliklari(slug)`, `kick_url(slug)`.
Komutlar (arka planda): `dinlemeyi_baslat/durdur()`, `tekrar_dene()`, `tunel_yeniden_ac()`, `yenile()`, `chat_izle(slug)/chat_birak()`. Ham servis: `depo.sv` (ağ/yavaş çağrıları `arka_plan` ile yap).

## Kurallar
- Ham hex yazma; `tema` kullan. Metinler Türkçe. Yavaş iş = `arka_plan`. Kesilen metin `Elide` + tooltip. Düğme asla metinden küçük olmaz (`Dugme` bunu yapar).

| `tepsi_hafif.py` | `main()` | Pencere kapanınca / `--tepside` ile açılan HAFİF tepsi süreci (QtWidgets+QtNetwork; servis/QML/mpv yok). Durumu data/durum/*.json'dan okur; "Tamamen kapat" alt süreçte `servis.tumunu_kapat` çağırır |
