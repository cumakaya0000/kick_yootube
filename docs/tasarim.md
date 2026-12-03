# Olay Anı — Arayüz Tasarımı v2 (PySide6)

Hedef kalite: Linear / Discord / OBS. Koyu, sakin, yoğun ama sıkışık değil. Kural: **her ekran "şu an ne oluyor?" sorusunu cevaplar; hiçbir yerde "veri yok" ya da boş sıfır görünmez.** Sayaçlar ve grafikler diskteki kayıt geçmişinden dolar (servis okur), dinleyici açılışına bağlı olmaz.

Uygulama adı **Olay Anı**, dil Türkçe. Tek pencere, **en az 1280x800**, varsayılan 1440x900, 1920x1080'de tam kullanır.

v1'in şikayetleri ve karşılığı:

| Şikayet | Çözüm |
|---|---|
| Sıkışık, amatör | 8 px ızgara, 24-32 px kenar boşluğu, 3 katmanlı yüzey, ikon seti, tipografi ölçeği (§1) |
| "Klasör" düğmesi kesiliyor | Sağ eylem sütunu sabit genişlik + yapışık; düğmeler asla metinden küçülmez (§2.5) |
| Kartlarda "veri yok", "0 msj/dk" | Çevrimdışı kartın kendi hâli var: son yayın, bugünkü toplam, saatlik grafik (§4.1) |
| Klasörler boş | Olay oluşunca PDF/yorum/meta otomatik; dosya durumu satırda görünür (§6, §7) |
| "Mesaj bugün 0" ama binlerce kayıt | Sayaç diskten (bugünkü JSONL) okunur, dinleyici sayacına bağlı değil |
| Tünel adresi değişti, fark edilmedi | Kapatılamaz kırmızı bant, tüm ekranların üstünde, zil + sistem bildirimi (§3.3) |

---

## 1. Tasarım sistemi

Kod karşılığı: `arayuz/tema.py` (sabitler + QSS üretici), `arayuz/ikonlar/` (SVG), `arayuz/bilesenler/` (ortak widget'lar). **İki frontend de renk/ölçü/yazı değerlerini sadece `tema.py`'den okur; ekran kodunda ham hex yazılmaz.** (`tema.py` frontend-1'indir; frontend-2 ilk adımda bu belgedeki değerlerle aynı adlı bir kopyayla başlar, dosya hazır olunca ona geçer. Ad farkı çıkarsa belgedeki ad esastır.)

### 1.1 Renk tokenları
Ad biçimi `renk.<ad>`; Python'da `T.ZEMIN` gibi büyük harf.

**Yüzey katmanları** (koyu lacivert-siyah, aşağıdan yukarıya):

| Token | Hex | Kullanım |
|---|---|---|
| `zemin` | `#0B0E11` | pencere arka planı, içerik alanı |
| `yan` | `#10151A` | sol menü, üst çubuk |
| `kart` | `#161C22` | kart, tablo gövdesi, panel |
| `yukseltilmis` | `#1B232B` | kart içi kutu, giriş alanı, açılır menü, diyalog |
| `hover` | `#212A33` | üzerine gelinen satır/kart/düğme |
| `secili` | `#E8264F1F` | seçili satır/menü (kırmızı %12) + solda 3 px `marka` şeridi |
| `cizgi` | `#2A343E` | 1 px kenarlık, ayırıcı |
| `cizgi_guclu` | `#3A4652` | giriş çerçevesi, düğme çerçevesi |
| `perde` | `#000000A0` | diyalog arkası karartma |

**Yazı:** `yazi` `#F2F5F7` · `yazi2` `#9AA7B2` (≥7:1) · `yazi3` `#667380` (sadece pasif/yer tutucu, ≥3:1, asıl bilgi için kullanılmaz) · `yazi_ters` `#0B0E11` (sarı zemin üstü).

**Marka:**
- `marka` `#E8264F` — şerit, ikon, odak dışı vurgu, puan çubuğu, ≥24 px yazı. Küçük yazıda KULLANILMAZ.
- `marka_dugme` `#D92048` (üstüne beyaz, 4,9:1) · `marka_hover` `#EF3F65` · `marka_basili` `#B91A3C` · `marka_soluk` `#E8264F22` · `marka_yazi` `#FF6B8A` (küçük kırmızı yazı gerekirse).
- `sari` `#FFD166` — ikinci vurgu: grafik çizgisi, puan rakamı, yeni olay işareti, seçili çip, odak halkası. `sari_soluk` `#FFD16622`. Uyarı için KULLANILMAZ.

**Durum:**
- `canli` `#53FC18` — SADECE nokta, rozet, ✓. Düğme/dolgu zemini olmaz. `canli_soluk` `#53FC1818`.
- `kapali` `#667380` (gri nokta) · `bilgi` `#4DA3FF` (açılıyor, üretiliyor, bekleniyor) · `bilgi_soluk` `#4DA3FF18`.
- `uyari` `#FF9F43`, `uyari_soluk` `#FF9F4318`, çerçeve `#FF9F4366`.
- `hata` (bordo): zemin `#3A0F1C`, çerçeve `#FF7A90`, yazı `#FFB3C0`, simge `#FF7A90`. Ağır bant zemini `#47101F` (§3.3).
- Kural (v1'den): vurgu kırmızısı `marka` hata zemini OLMAZ. Tek istisna kapatılamaz bant: bordo zemin + 4 px `marka` sol şerit (kırmızılık şeritten gelir).
- Kontrast (zemin/kart): `yazi` 17/15 · `yazi2` 7,3/6,5 · `#FFD166` 13/11,6 · `#FF6B8A` 7/6,3 · `#FF9F43` 9/8 · `#53FC18` 14/12 · `#FFB3C0` 11/10 · beyaz üstü `#D92048` 4,9.
- Renk tek başına anlam taşımaz: rozet/durumda hep nokta+yazı ya da ikon.

**Nick renkleri (chat):** Kick'ten gelen renk kullanılır; zemine karşı 4,5:1 altındaysa açıklığı otomatik artırılır (HSL L ≥ 62). Renk yoksa `nickrenk_varsayilan` `#9AA7B2`.

### 1.2 Izgara, köşe, gölge
- **Birim 8 px.** Ölçek: `s1`=4, `s2`=8, `s3`=12, `s4`=16, `s5`=24, `s6`=32, `s7`=48. Kart içi 16 (yoğun kart 12), kartlar arası 16, sayfa kenarı 24 (içerik ≥1400 px genişse 32), bölümler arası 24.
- **Köşe `r`:** `r_giris`=8 · `r_dugme`=10 · `r_kart`=12 · `r_diyalog`=16 · `r_rozet`=999 · `r_kucuk`=6 (küçük resim, çip içi).
- **Gölge** (Qt'de `QGraphicsDropShadowEffect`, yalnız yükselen katmanlarda): `golge_1` açılır menü/tooltip: blur 24, y 8, `#00000066` · `golge_2` diyalog/çekmece: blur 48, y 16, `#00000099`. Kartlarda gölge yok (1 px çizgi yeter).
- Yüksekliklere göre: kontrol (düğme, giriş) 36 (kompakt) / 40 (varsayılan) / 48 (birincil büyük). Tıklama alanı ≥ 36x36, ana eylemler ≥ 40.

### 1.3 Tipografi
Aileler: **Inter** (arayüz; yoksa Noto Sans), **JetBrains Mono** (yoksa Noto Sans Mono; saat, kimlik, adres, kod), emoji: **Noto Color Emoji**. Sayı gösteren her yerde tabular rakam (Inter için `tnum` özelliği; olmuyorsa mono). Sayı biçimi Türkçe: `12.480`, `50,7x`, `%0,4`. Süre `3 sa 12 dk`, `45 sn`, VOD `1:12:05`, saat `00:48:24`.

| Token | Boyut / ağırlık / satır yük. | Nerede |
|---|---|---|
| `t_sayi_xl` | 32 / 700 / 36, tabular | Ana ekran KPI, puan (olay başlığı) |
| `t_sayi_l` | 24 / 700 / 28, tabular | Kart içi büyük sayı |
| `t_baslik1` | 22 / 700 / 28 | Sayfa başlığı |
| `t_baslik2` | 16 / 600 / 24 | Bölüm/kart başlığı |
| `t_govde` | 14 / 400 / 20 | Normal metin, tablo hücresi |
| `t_govde_k` | 14 / 600 / 20 | Vurgulu metin, düğme |
| `t_kucuk` | 12 / 400 / 16 | Açıklama, etiket, ikincil bilgi |
| `t_mikro` | 11 / 600 / 14, büyük harf, harf aralığı +0,06 em | Rozet, sütun başlığı, bölüm üst etiketi |
| `t_mono` | 13 / 400 / 18 | Saat, adres, no |
| `t_chat` | 14 / 400 / 20 (nick 600) | Chat akışı |

### 1.4 İkon seti
Lucide stili çizgi ikonlar (24x24 viewBox, 1,75 px çizgi, yuvarlak uçlar, `currentColor`). Projeye gömülü: `arayuz/ikonlar/<ad>.svg`, `QSvgRenderer` ile istenen renk/boyutta çizilir (`ikon("ad", boyut=16, renk=T.YAZI2)`). Boyutlar 16 (satır içi), 20 (menü/düğme), 24 (başlık), 48 (boş durum, soluk). Lisans: Lucide (ISC), `ikonlar/LISANS.txt`.

Liste (dosya adı = Lucide adı): `layout-dashboard` (Ana Ekran) · `list-checks` (Olaylar) · `settings` · `bell` · `bell-ring` · `play` · `square` (durdur) · `pause` · `refresh-cw` · `rotate-ccw` (geri al) · `copy` · `check` · `check-circle-2` · `x` · `x-circle` · `alert-triangle` · `alert-circle` · `info` · `external-link` (Kick'te aç) · `folder-open` · `file-text` (PDF) · `images` (yorumlar) · `file-json` (meta) · `clapperboard` (kesit) · `film` (taslak) · `audio-lines` (ses) · `zap` (tepki/an) · `flame` (yüksek puan) · `clock` · `hourglass` (bekleniyor) · `loader-2` (dönen) · `search` · `filter` · `arrow-up-down` · `chevron-down` · `chevron-right` · `chevron-left` · `arrow-down` · `table-2` (tablo görünümü) · `layout-grid` (kart görünümü) · `tag` · `thumbs-up` (gerçek) · `thumbs-down` (sahte) · `radio` (canlı yayın) · `wifi` · `wifi-off` · `globe` · `link` · `shield-check` · `users` (izleyici) · `eye` · `message-square` · `download` · `upload` · `trash-2` · `plus` · `power` · `volume-2` · `volume-off` · `shuffle` (yeniden seç) · `image-off` (küçük resim yok) · `hash` · `sparkles` (yeni) · `ellipsis` · `minimize` yok (gerek yok).

### 1.4.1 Grafik stili (pyqtgraph; QtCharts KULLANILMAZ)
Tek sınıf ailesi `HizGrafigi` (F1) `pyqtgraph.PlotWidget` üzerine kurulur; bütün grafikler bu stili kullanır (F2 olay grafiğinde `HizGrafigi.olay` modunu çağırır).
- Zemin `kart` (şeffaf widget, `setBackground(None)`), `antialias=True`, fare sürükleme/yakınlaştırma kapalı (`setMouseEnabled(False, False)`), menü kapalı, `hideButtons()`.
- **Çizgi:** `sari` `#FFD166`, 2 px (mini 1,5 px), yuvarlak birleşim; dolgu: çizgiden `zemin`e doğru `#FFD16638` → `#FFD16600` dikey degrade (`fillLevel=0`, `fillBrush` LinearGradient). Veri noktası işareti yok; sadece son nokta 6 px dolu `sari` daire + 12 px %25 halka.
- **Normal hız çizgisi:** `InfiniteLine(angle=0)`, `yazi3`, 1 px, kesikli (`DashLine`); sağ uçta 11 px "normal" etiketi (sadece `buyuk` modda).
- **Eksenler:** `buyuk`/`olay` modunda alt (zaman, `HH:MM`, en çok 6 etiket) ve sol (msj/dk, en çok 4 etiket) eksen; yazı `t_kucuk` `yazi2`, eksen çizgisi YOK (`setPen(None)`), kenar boşluğu 8. `mini` modda eksen yok; sadece sağ üstte tepe değer ve alt uçta ince saat etiketleri (`t_mikro`) çizilir.
- **Izgara:** yalnız yatay, 1 px `#2A343E` %60 (`showGrid(x=False, y=True, alpha=0.3)`), en çok 4 çizgi.
- **Olay işaretçisi (yakalanan an):** `InfiniteLine(angle=90)` 1 px `marka`; tepesinde 10 px sarı elmas (`ScatterPlotItem`, symbol `d`), yanında `#006` `t_mikro`. Gerçek ✓ → elmas çerçevesi `canli`; sahte → %40 opaklık. Tıklama `sigClicked`; hover'da çizgi 2 px.
- **Hover etiketi:** fare altında dikey 1 px `yazi3` çizgi (`SignalProxy`, 60 fps sınırı) + yüzen etiket (tooltip stili §1.7): `12:38:30 · 142 msj/dk`; işaretçi yakınında (±8 px) önce "#006 · 4,2x · oha ×142" gösterir. Çizgi üzerinde 6 px `sari` daire imleci izler.
- **Yayın yok aralığı:** `LinearRegionItem` (sabit, tıklanamaz), çapraz tarama fırçası `#667380` %25; üstüne `t_mikro` "YAYIN YOK".
- **Bugün saatlik sütun** (çevrimdışı kart): `BarGraphItem`, sütun genişliği 0,8, `sari` %70, güncel saat `sari` %100, boş saat 2 px `cizgi`.
- **Olay penceresi bandı:** `LinearRegionItem(-25..bitiş)` (bitiş = olayın gerçek kesit sonu, max(chat normal, tepki)+5) fırça `marka_soluk`, kenarlık yok.
- Veri 2 sn'de bir `setData` ile güncellenir (yeniden oluşturma yok); Y ekseni otomatik ama alt sınır 0, üst sınır `max*1.15` (min 10).

### 1.5 Hareket
Süreler: `hareket_hizli`=120 ms (hover, basılı), `hareket_normal`=180 ms (panel, rozet, çip), `hareket_yavas`=280 ms (çekmece, diyalog, toast). Easing: giriş `OutCubic`, çıkış `InCubic`, karşılıklı `InOutCubic`. Sürekli hareket sadece: "açılıyor/üretiliyor" dönen ikon, "canlı" noktada 2 sn nabız (opaklık 100→55 %), yeni olay satırı 3 sn sarı vurgu sönmesi. Grafik güncellemesi 2 sn'de bir, çizgi yumuşak kayar (200 ms). `Azaltılmış hareket` ayarı gerekmez; ama sürekli animasyon yukarıdakilerle sınırlıdır.

### 1.6 Etkileşim durumları (her etkileşimli öğe)
| Durum | Görünüm |
|---|---|
| normal | tanıma göre |
| hover | zemin `hover`, çerçeve `cizgi_guclu`→`yazi3`; imleç el |
| basılı | zemin bir ton koyu (`kart`), içerik 1 px aşağı değil, sadece koyulaşır |
| odak (klavye) | 2 px `sari` halka, 2 px dışarıda; kırmızı düğmede de görünür |
| devre dışı | %40 opaklık, imleç yasak, tooltip nedeni söyler ("Dinleyici kapalı") |
| seçili | `secili` zemin + 3 px `marka` sol şerit (listede) / `sari` alt çizgi (sekme) |
| hata | çerçeve `#FF7A90` + ✕ ikonu + altında 12 px hata metni |
| yüklenirken | düğmede `loader-2` + "…" yazısı, genişlik değişmez |

### 1.7 Kaydırma çubuğu ve araç ipucu
- Dikey kaydırma: 10 px alan, 6 px yuvarlak tutamak `#2A343E`, hover `#3A4652`, basılı `#667380`; ray şeffaf; fare üzerinde değilken 1 sn sonra 4 px'e incelir. Yatay aynı. Her `QScrollArea`/liste bu stili alır (`tema.qss()`).
- **Tooltip:** 400 ms sonra; zemin `yukseltilmis`, 1 px `cizgi_guclu`, `r_kucuk`, 12 px, iç boşluk 8x6, en çok 320 px (uzun metin satır kırar), `golge_1`. Fareyi ayırınca 100 ms'de kaybolur. Kesilmiş (…) her metinde tam metin tooltip'tedir.

---

## 2. Uygulama iskeleti

### 2.1 Pencere düzeni
```
+----------------------------------------------------------------------------------+
| UYARI BANDI (kapatılamaz, sadece sorun varsa; 1-2 satır + "+N daha")  yük. 56-120|
+--------+-------------------------------------------------------------------------+
| SOL    | ÜST ÇUBUK  yük. 56 : sayfa başlığı / yol      [durum çipleri]       [zil] |
| MENÜ   +-------------------------------------------------------------------------+
| 232 px |                                                                         |
|        |   İÇERİK (sayfa kaydırması burada; üst çubuk ve menü sabit)             |
|        |                                                                         |
+--------+-------------------------------------------------------------------------+
```
Bant en üstte, tam genişlik (menünün de üstünde) → hiçbir ekranda gözden kaçmaz. Sorun yoksa yükseklik 0.

### 2.2 Sol menü (232 px, `yan` zemin, sağda 1 px `cizgi`)
```
+------------------------+
| [simge 28]  Olay Anı   |   üst: 64 px
|------------------------|
|  [dashboard] Ana Ekran |   40 px satır, Ctrl+1, seçili: secili + şerit
|  [list] Olaylar     (3)|   sağda etiketsiz olay sayısı (sarı rozet)
|  [gear] Ayarlar        |
|                        |
|  YAYINCILAR            |   t_mikro, yazi3
|  (E) Elraenn    * 142  |   28 px yuvarlak baş harf, canlıysa yeşil nokta,
|  (R) RRaenee    * 87   |   sağda mesaj/dk (tabular); çevrimdışı: gri nokta + "—"
|  (P) PintiPanda   ○    |   tıklanınca Yayıncı Detay
|  (B) Burak Oyunda * 12 |
|                        |
|------------------------|
|  (o) Dinleyici çalışıyor|  alt: durum noktası + süre; tıklayınca durum paneli
|      v2.0              |
+------------------------+
```
Yayıncı adı uzunsa tek satır, sonu "…", tooltip tam ad. Yayıncı sayısı 8'den çoksa liste kaydırılır (alt kısım sabit).

### 2.3 Üst çubuk (56 px, `yan`, altta 1 px `cizgi`)
Solda: sayfa başlığı (`t_baslik1`) + alt sayfada yol ("Olaylar › #006 · rraenee"; geri oku `chevron-left`, Alt+←).
Sağda, soldan sağa **durum çipleri** (her biri 32 px yüksek, nokta + etiket + değer, tıklanınca altında açılır panel):

| Çip | Metin örnekleri | Renk / açılır panel |
|---|---|---|
| Dinleyici | `● Dinliyor · 3 sa 12 dk` / `○ Kapalı` / `◔ Açılıyor…` / `✕ Hata` | nokta durumla; panel: Başlat/Durdur düğmesi, adım listesi, son 5 uyarı |
| Tünel | `Tünel · Açık` / `Tünel · Adres değişti` / `Tünel · Kapalı` | adres + Kopyala, son sağlık testi, [Adresi test et] |
| Kick | `Kick · Mesaj geliyor` / `Kick · 2 dk sessiz` / `Kick · Ulaşılamıyor` | Ağ: doğrudan/proxy, gecikme ms, [Bağlantıyı dene] |
| Kesit (→ §16.5) | `Kesit · Çalışıyor` / `Kesit · İniyor %42` / `Kesit · Duraklatıldı: engel` / `Kesit · Kapalı` | Tünel çipinden sonra; panel: durum cümlesi, [Duraklat]/[Devam Et] |
| Mesaj bugün | `Bugün 12.480 mesaj` | tooltip: "Bugün kaydedilen toplam. Dinleyici kapalıyken gelenler dahil değildir." Diskten |
| Kayıp | `Kayıp %0,0` (0 ise gri; >%1 turuncu ⚠; >%5 bordo ✕) | tooltip: "Kick'in bize ulaştıramadığı tahmini mesaj oranı." |
| Zil | `bell` + okunmamış sayı rozeti (`marka_dugme`, beyaz rakam, 99+) | bildirim çekmecesi (§9) |

Dar durum (içerik < 1100 px): "Kayıp" ve "Mesaj bugün" çipleri tek "İstatistik" çipine birleşir; çip yazıları kısalır (`Dinliyor`, `Tünel`, `Kick`), değerler tooltip'e gider. Çipler asla satır kırmaz, taşarsa en sağdan `ellipsis` menüsüne girer.

### 2.3.1 Dinleyici başlat/durdur
Üst çubuk panelinde ve Ana Ekran şeridinde aynı düğme. Başlat: "Dinlemeyi Başlat" (birincil kırmızı). Durdur: "Dinlemeyi Durdur" (ikincil), onay: "Dinleme durursa o sürede gelen mesajlar kaydedilmez. Durdurulsun mu?" [Vazgeç] [Durdur]. Açılırken adımlar: Tünel · Kick aboneliği · Dinleme (biten ✓, süren dönen ikon). Hata: bordo panel, başlık + tek cümle neden + [Tekrar Dene] [Ayrıntı] (son 20 log satırı). "Kendiliğinden yeniden deneniyor (45 sn sonra)".

### 2.4 Duyarlı kurallar
İçerik genişliği (pencere − menü 232) üç aralık:

| Ad | İçerik genişliği | Pencere örneği | Kenar | Yayıncı kartı | Diğer |
|---|---|---|---|---|---|
| `S` | < 1100 | 1280 (içerik 1048) | 24 | 2 sütun (4 yayıncı → 2x2) | tablo ikincil sütunları satır altına iner |
| `M` | 1100–1399 | 1366–1599 | 24 | 3 sütun (≤4 yayıncıda 2) | |
| `L` | ≥ 1400 | 1920 (içerik 1688) | 32 | 4 sütun (kart 390-410 px) | tüm tablo sütunları tek satır, chat paneli 520 px |

- Kart ızgarası: `sütun = clamp(floor((genişlik+16) / (min_kart+16)), 1, 4)`, `min_kart` = 320; yayıncı sayısı ≤ 4 ise sütun sayısı yayıncı sayısına bölünebilen en büyük değer seçilir (yetim kart kalmaz). Kartlar sütunu eşit doldurur (stretch).
- İçerik en çok **1800 px** genişler, daha geniş ekranda ortalanır.
- Yükseklikler esnek: sayfa kaydırılır, üst çubuk/menü sabit. Min yükseklik 800'de Ana Ekran şeridi + kartların ilk satırı + "Son yakalanan anlar" başlığı ekranın ilk görüşünde görünür.
- Sütun genişlikleri piksel değil metin ölçüsüne göre (`QFontMetrics`) hesaplanır; Qt ölçek faktörü (%90-130) bozmaz.

### 2.5 Kesilme ve taşma kuralları (zorunlu)
1. **Düğmeler asla küçülmez:** `setMinimumWidth(sizeHint().width())`. Yer yetmezse satır sarar ya da düğme `ellipsis` menüsüne girer; kesilmez.
2. **Sayılar, saatler, puanlar asla kısaltılmaz.** Sütun min genişliği en uzun olası değerden (`99.999`, `999,9x`, `99:59:59`) hesaplanır.
3. **Metin:** tek satırda sonu `…` (`Qt.ElideRight`); yol/adres ortası `…` (`ElideMiddle`: `https://abc…flare.com/kick/webhook`). Her kısaltılmış metinde tam metin tooltip.
4. **Tablo:** sağ "eylem" sütunu (Kick'te aç, Klasör, ⋯) **sabit genişlik** ve yatay kaydırmada yapışık; hiçbir zaman dışarı itilmez. Tablo yatay kaydırma çubuğu yalnız tüm kurallar yetmezse çıkar (olmaması hedef).
5. Çok satırlı alanlar (açıklama, uyarı) kelime sarar; en çok 3 satır, sonra "…" + tooltip/ "Devamı".
6. Etiket/çip uzunsa en çok 24 karakter + "…".
7. Test: 1280x800 + Qt ölçek %130 ve 1920x1080 + %90'da elle gezin; hiçbir metin kenara değmemeli (denetci ekran görüntüsü alır).

---

## 3. Ortak bileşenler (frontend-1 ve frontend-2 aynı adlarla kullanır)

`arayuz/bilesenler/` altında; her biri tek dosya. Sahip: **F1** = frontend-1, **F2** = frontend-2. Başkasının bileşenini değiştirmez; istek patrona/ilgili ajana.

| Bileşen (sınıf) | Sahip | Tanım |
|---|---|---|
| `Dugme(metin, tur, ikon=None, boyut)` | F1 | `tur`: `birincil` (zemin `marka_dugme`, beyaz kalın), `ikincil` (şeffaf, 1 px `cizgi_guclu`, hover çerçeve `marka`), `hayalet` (çerçevesiz, hover `hover`), `tehlike` (şeffaf, `#FF7A90` çerçeve+yazı+`trash-2`/`x`). Boyut 36/40/48. Sadece ikonlu düğme: 36x36 + tooltip + `accessibleName`. `yukleniyor(True)` içinde `loader-2`. Birincil ile tehlike yan yana konmaz |
| `Rozet(metin, tur)` | F1 | 24 px, `r_rozet`, nokta/ikon + `t_mikro`. `tur`: `canli` (yeşil nokta, `canli_soluk` zemin), `cevrimdisi` (gri), `sessiz` (turuncu ⚠), `hata` (bordo ✕), `acilis` (mavi nabız), `bilgi`, `sari` (sayaç, "Klip 4"), `gercek` (✓ yeşil), `sahte` (✕ #FF7A90) |
| `Kart` | F1 | `kart` zemin, 1 px `cizgi`, `r_kart`, iç 16. `tiklanabilir` ise hover `hover`, odak halkası |
| `SayacKutusu(baslik, deger, alt=None, ton)` | F1 | 12 px başlık, `t_sayi_l` değer, isteğe alt satır (karşılaştırma/birim). `ton`: normal, uyari, hata |
| `HizGrafigi(...)` | F1 | §4.1.2 ve §5; modlar: `mini` (kart, 56 px), `buyuk` (detay, 220 px), `olay` (olay detayı, ±60 sn) |
| `YayinciKarti` | F1 | §4.1.1 |
| `ChatAkisi` + `ChatSatiri` | F1 | §5.1; Olay Detay'da salt okunur kipte F2 de kullanır (`ChatSatiri` ortak) |
| `NickRenkli`, `RozetSimgesi`, `EmotePili` | F1 | chat parçaları (§5.1) |
| `BosDurum(ikon, baslik, aciklama, dugme=None)` | F2 | ortada 48 px soluk ikon, `t_baslik2`, `t_govde` `yazi2` tek cümle, ≤1 düğme |
| `Iskelet(en, boy)` | F2 | `hover` zeminli kutu, 1,4 sn nabız; 10 sn'den uzunsa altına "Biraz uzun sürüyor… [Tekrar dene]" |
| `HataPaneli(baslik, metin, eylemler)` | F2 | bordo zemin + çerçeve + `x-circle`; `Ayrıntı` açılır log |
| `UyariBandi` | F2 | §3.3 |
| `Toast`, `ToastYoneticisi` | F2 | §9; F1 de `toast.goster(tur, metin, eylemler)` çağırır |
| `BildirimCekmecesi` | F2 | §9 |
| `KopyalaAlani(metin)` | F2 | salt okunur mono kutu (`ElideMiddle`) + [Kopyala]; basınca 2 sn "Kopyalandı ✓", panoya yazar |
| `Onay(baslik, metin, sol, sag, tehlikeli)` | F2 | 440 px diyalog, `perde` arkası; sol vazgeç, sağ işlem |
| `KesitCipi`, `KapakKucuk`, `Oynatici`, `KesitDurumKarti`, `KlipListesi`, `PencereDiyalogu`, `MotorCipi` (F2); `KuyrukKarti` (F1) | F2 / F1 | §16.0 (otomatik kesit) |
| `OlaySatiri`, `OlayKarti`, `OlayTablosu`, `FiltreCubugu`, `DosyaDurumu` | F2 | §6-7; F1 "son yakalanan anlar" şeridinde `MiniOlayKarti` (F1) kullanır, tıklayınca F2'nin Olay Detay'ına `gezin("olay", tarih, no)` ile gider |
| `AyarBolumu`, `AyarSatiri(ad, aciklama, kontrol)`, `Anahtar` (toggle) | F2 | §8 |
| `gezin(hedef, **param)` | F1 (ana pencere) | tek yönlendirme: `"ana"`, `"olaylar"` (`yayinci=`, `etiket=`), `"olay"` (`tarih`,`no`), `"yayinci"` (`ad`, `an_no=`), `"ayarlar"` (`bolum=`) |

Süre/sayı biçimleri tek yerde: `arayuz/bicim.py` (F1 yazar): `sayi(12480)`→"12.480", `kat(50.7)`→"50,7x", `sure(sn)`→"3 sa 12 dk", `goreli(zaman)`→"3 saat önce", `vod(sn)`→"1:12:05". İkisi de bunu kullanır.

### 3.1 Durum rozeti (özet)
| Rozet | Metin | Görünüm |
|---|---|---|
| canlı | `CANLI` | yeşil nokta (nabız) + yeşil yazı, `canli_soluk` zemin |
| çevrimdışı | `ÇEVRİMDIŞI` | gri nokta, `yazi2` |
| sessiz | `SESSİZ` | `alert-triangle` turuncu, çerçeve `uyari` |
| açılıyor | `AÇILIYOR` | mavi nabız nokta |
| hata | `HATA` | bordo zemin ✕ |
| bağlantı yok | `BAĞLANTI YOK` | `wifi-off` bordo |
| kapalı (dinleyici) | `DİNLENMİYOR` | gri, yayıncı kartı %70 |

### 3.2 Olay satırı (özet; ayrıntı §6.2)
`#006` mono · yayıncı · saat · puan (≥10 `sari` kalın, flame ikonu) · VOD zamanı · en çok yazılanlar çipleri · dosya durumu ikonları · etiket · eylemler. Yeni olayda 3 sn `sari_soluk` vurgu.

### 3.3 Uyarı bandı (F2) — kapatılamaz
Tam genişlik, ekranın en üstü, zemin `#47101F`, altta 1 px `#FF7A90`, solda 4 px `marka` şerit, simge `alert-triangle`/`x-circle`, metin `#FFB3C0`/beyaz. **Kapatma düğmesi yoktur, sorun çözülmeden kalkmaz.** Çözülünce yeşil "Düzeldi ✓" bant 5 sn gösterilip yok olur. Aynı anda 2 satır görünür; fazlası "+N uyarı daha" (tıklayınca liste). Öncelik: tünel adresi > webhook kapalı > bağlantı yok > sessiz yayıncı.

**Bant A — Tünel adresi değişti** (en öncelikli). Durum makinesi:

1. `BEKLIYOR` (adres değiştiği an):
```
| (!) Webhook adresi değişti — Kick'e yeni adresi girmezsen mesaj gelmez.                       |
|     Yeni adres:  https://abc-def-ghi.trycloudflare.com/kick/webhook  [Kopyala]                |
|     [Kick ayarlarını aç ↗]                                              [Güncelledim]         |
```
   - [Kopyala] → "Kopyalandı ✓".
   - [Kick ayarlarını aç] → tarayıcıda `https://kick.com/settings/developer`. Bantta tek satır talimat: "Uygulamanı seç → Webhook URL alanındaki eski adresi sil → yenisini yapıştır → Kaydet." (en dar pencerede 2. satıra iner, kesilmez).
   - Eski adres tooltip'te: "Eski adres: …".
2. `DOGRULANIYOR` ([Güncelledim] basılınca): düğme pasif + dönen ikon. Metin: "Kick'ten ilk mesaj bekleniyor… (0:42)" sayaç ilerler; arka planda `adres_kontrol()` 5 sn'de bir. Adres kutusu ve [Kick ayarlarını aç] görünür kalır.
3. `ZAMAN_ASIMI` (3 dk'da mesaj yok): "Hâlâ mesaj gelmiyor. Adresi doğru yapıştırdığından ve Kaydet'e bastığından emin ol." + [Tekrar kontrol et] [Adresi tekrar kopyala]. Bant kalır.
4. `COZULDU` (ilk mesaj geldi): bant yeşil nokta + "Adres doğrulandı, mesajlar geliyor ✓" 5 sn, sonra kalkar; toast + zil kaydı.
Yeniden açılışta durum kalıcıdır (`webhook_adresi_degisti` true ise doğrudan 1. durum).

**Bant B — Canlı yayıncı sessiz:** turuncu varyant (zemin `uyari_soluk` üstüne koyu, çerçeve `uyari`, ⚠): "**RRaenee** canlı ama 2 dk'dır mesaj gelmiyor. Adres değişmiş ya da Kick'te webhook kapanmış olabilir." [Durumu kontrol et] [Yayıncıyı aç]. Birden çok yayıncı: tek satırda "RRaenee, Elraenn 2 dk'dır sessiz". Eşik: canlı + ≥120 sn mesaj yok (yayıncı kartındaki `sessiz`, bant 120 sn'de açar, kart rozeti 300 sn'de SESSİZ olur). Mesaj gelince kalkar.

**Bant E — Otomatik kesit duraklatıldı** (turuncu varyant, en düşük öncelik; chat'i etkilemez): "Otomatik kesit duraklatıldı — Kick 3 kez engelledi." + [Devam Et] → **§16.5**.

**Bant C — Webhook Kick'te kapalı** (bordo): "Kick webhook'u kapatmış. Mesaj gelmiyor." [Yeniden aç] [Ayrıntı]. **Bant D — Bağlantı yok:** "İnternete ulaşılamıyor. Telefon proxy'si açık mı? (10.0.0.1:1080)" [Tekrar dene] [Ağ ayarları].

---

## 4. Ana Ekran (F1)

Amaç: 5 saniyede "dinleniyor mu, kim yayında, ne kadar mesaj, bir an yakalandı mı?"

### 4.1 Düzen — 1280x800 (içerik 1048, S)
```
+--------+-----------------------------------------------------------------------------+
| MENÜ   | Ana Ekran                          [Dinliyor 3sa12dk][Tünel][Kick][Kayıp][🔔 2]|
|        |-----------------------------------------------------------------------------|
|        | +-- GENEL DURUM ŞERİDİ (kart, 96 px) -----------------------------------+    |
|        | | (o) DİNLİYOR     MESAJ BUGÜN   MESAJ/DK    BUGÜN AN    TÜNEL        |    |
|        | | 3 sa 12 dk       12.480        314         9           Açık · ok    |    |
|        | | [■ Durdur]       ▲ 8% dünden   4 yayıncı   2 gerçek    adres ✓       |    |
|        | +-----------------------------------------------------------------------+    |
|        | Yayıncılar                                              4 yayıncı · 2 canlı  |
|        | +--------------------------------+ +--------------------------------+        |
|        | | [küçük resim 16:9 ] RRaenee    | | [küçük resim, soluk] Elraenn   |        |
|        | |  [CANLI]  1:04:12 · 12,4B izl. | |  [ÇEVRİMDIŞI]                  |        |
|        | | Valorant - sohbet başlığı...   | | Elraenn çevrimdışı             |        |
|        | | Kategori: Just Chatting        | | Son yayın 3 saat önce (2 sa 10)|        |
|        | | ~~~~ 30 dk grafik ~~~~~ 142/dk | | Bugün 4.812 mesaj · 5 an       |        |
|        | | Dinlenen 3 sa 05 · Bugün 3 an  | | ▂▃▅▇▅▃▂▁ bugün saat saat       |        |
|        | | Son an: #006 · 12 dk önce 4,2x | | Son an: #002 · 3 sa önce 3,5x  |        |
|        | +--------------------------------+ +--------------------------------+        |
|        | +--------------------------------+ +--------------------------------+        |
|        | |  PintiPanda ... (aynı kart)    | |  Burak Oyunda ... (aynı kart)  |        |
|        | +--------------------------------+ +--------------------------------+        |
|        | Son yakalanan anlar                                   [Tümünü gör →]         |
|        | [#006 rraenee 4,2x 12dk]  [#005 elraenn 3,1x 1sa] [#004 ...]  ← yatay kaydır  |
+--------+-----------------------------------------------------------------------------+
```
1920x1080 (L): şerit aynı ama KPI hücreleri genişler ve 6. hücre "Dinlenen yayıncı 4/4" eklenir; kartlar tek satırda 4 yan yana (kart ~395 px); "Son yakalanan anlar" şeridi kaydırmasız 5-6 kart gösterir. 1280'de 2x2 kartlar kaydırmayla ulaşılır, şerit ve ilk kart satırı ilk görünümde.

### 4.1.1 Genel durum şeridi
`Kart`, içte 5-6 eşit hücre, aralarında 1 px dikey çizgi:
1. **Dinleyici:** nokta + `DİNLİYOR`/`DİNLENMİYOR`/`AÇILIYOR`/`HATA`, süre, [Dinlemeyi Başlat/Durdur] (36 px).
2. **Mesaj bugün:** `t_sayi_xl` "12.480" (diskten), alt: "dünden %8 fazla" (yoksa "Bugün ilk gün").
3. **Mesaj/dk:** son 1 dk toplam, alt: "4 yayıncıda".
4. **Bugün an:** sayı + alt "2 gerçek · 1 sahte · 6 etiketsiz".
5. **Tünel:** `Açık` + adres ✓ / "Adres değişti" (turuncu). Alt: son sağlık testi "2 dk önce ok".
6. (L) **Dinlenen:** "4/4 yayıncı".
Hücreler tıklanabilir: Mesaj/an → ilgili sayfa; tünel → Tünel ayarı.

### 4.1.2 Yayıncı Kartı (`YayinciKarti`)
Boyut: min 320x300 (S'de ~500x300; L'de ~395x300). Tıklanınca Yayıncı Detay. Sıra:

| Bölge | İçerik (CANLI) | İçerik (ÇEVRİMDIŞI) |
|---|---|---|
| Küçük resim | 16:9, `r_kucuk`, kartın üst yarısı (yükseklik oranla ~160 px); sol üstte `CANLI` rozeti, sağ üstte izleyici `users 12,4B` ve yayın süresi `clock 1:04:12`; Kick küçük resmi 60 sn'de bir yenilenir, önbellekli | son yayının küçük resmi %50 soluk üstünde `ÇEVRİMDIŞI`; yoksa baş harfli renkli kare (`image-off` değil) |
| Başlık | yayın başlığı `t_govde_k` 1 satır `…` + tooltip; altında `yazi2` "Kategori: Just Chatting" | "**RRaenee çevrimdışı**" + "Son yayın 3 saat önce · 2 sa 10 dk sürdü" |
| Grafik | **Son 30 dk mesaj hızı** (`mini`, 30 s dilim, 60 nokta), geçmişten DOLU, kesikli normal çizgi, sağ uçta güncel değer **"142 msj/dk"** `t_sayi_l` | **Bugün saat saat** sütunları (00:00→şimdi) + "Bugün 4.812 mesaj" |
| Alt satır 1 | `Dinlenen 3 sa 05 dk` · `Bugün 3 an` (sarı çip) | `Bugün 4.812 mesaj · 5 an` |
| Alt satır 2 | `Son an: #006 · 12 dk önce · 4,2x` (tıklayınca Olay Detay) | `Son an: #002 · 3 sa önce · 3,5x` |

- Sonu belli olmayan metin yok: sayılar hep gerçek. **"veri yok", "0 msj/dk", "—" yasak.**
- Canlı ama sessiz (≥300 sn): rozet `SESSİZ`; grafik soluk; satır "5 dk'dır mesaj gelmiyor" turuncu ⚠.
- Dinleyici kapalı: kart %70 opaklık, rozet `DİNLENMİYOR`, grafik son bilinen değerlerle donuk; alt satır "Dinleyici kapalı — son kayıt 12:31".
- Hiç kayıt yok (yeni eklendi): "{ad} henüz dinlenmedi" + "Yayına girince burada görünür." ikon `radio`.
- Canlıysa kart çerçevesi `canli` 1 px %60; çevrimdışıda `cizgi`.
- Yükleniyor: iskelet (küçük resim kutusu + 3 çizgi + grafik kutusu).
- Hata (kart): bordo şerit "Bilgiler alınamadı. [Tekrar dene]".
- PintiPanda Kick'te değilse (Ayarlar'da doğrulanmamış): rozet `KICK'TE DEĞİL`, metin "Bu yayıncı Kick'te bulunamadı." [Ayarlar'da düzelt].

### 4.1.3 İndirme kuyruğu kartı
Genel durum şeridinin altında, tam genişlik, sabit 120 px: şu an inen + yüzde + hız, sıradaki 3, bugün inen sayı/boyut, motor durumu → **§16.4**. Aşağıdaki kart ızgarası 16 px aşağı kayar.

### 4.2 Son yakalanan anlar şeridi
Yatay kaydırılan satır, en yeni solda, kartlar 280x108 (`MiniOlayKarti`): üstte `#006` + yayıncı + saat; ortada puan `t_sayi_l` sarı ("4,2x"); altta en çok yazılan ilk mesaj çipi ("oha ×142") ve dosya ikonları (✓ PDF, ✓ yorum, ⏳ kesit). Etiketsizse sağ üstte sarı nokta. Yeni olay gelince soldan kayarak girer (180 ms) + 3 sn vurgu. Boş: "Bugün henüz an yakalanmadı. Dinleyici çalışırken yakalanan anlar burada görünür." Dünkü/önceki gün anları da gösterilir (en son 12 olay, gün ayracıyla) — bugün boşsa bile şerit boş kalmaz.

### 4.3 Ana Ekran durumları
| Durum | Görünüm |
|---|---|
| Yükleniyor | şerit ve kartlar iskelet |
| Dinleyici kapalı | şerit "DİNLENMİYOR" + büyük birincil [Dinlemeyi Başlat]; kartlar %70; alt not "Kapalıyken gelen mesajlar kaydedilmez." |
| Açılıyor | şerit mavi nabız + 3 adım listesi |
| Çalışıyor | yukarıdaki normal hâl |
| Hata | şeritte bordo panel (§2.3.1); kartlar altında normal (geçmiş veri) |
| Yayıncı yok | `BosDurum("users", "Henüz yayıncı eklemedin.", "Takip etmek istediğin Kick yayıncılarını ekle.", [Ayarlar'a git])` |
| Çevrimdışı internet | bant D, kartlarda `BAĞLANTI YOK` rozeti, sayılar son değerde donar |

---

## 5. Yayıncı Detay (F1)
Girişi: sol menüde yayıncı adı, kart, olay satırındaki yayıncı. Yol: "Ana Ekran › RRaenee".

### 5.1 Düzen — 1280x800
```
| ‹ RRaenee [CANLI]  Valorant · 12,4B izl. · 1:04:12            [Kick'te aç ↗]        |
|-----------------------------------------------------------------------------------|
| SOL SÜTUN (içerik %55)                          | SAĞ: CANLI CHAT (436 px)           |
| +--- Mesaj hızı ----[30 dk|2 sa|Bugün]------+  | +-- Canlı chat ------ [⏸ Durdur] -+|
| | 300 msj/dk  ... .^.. ◆#006 ....   ...     |  | |12:41:02 [mod]Kullanici: oha :E: ||
| | normal ---------- /\  ◆#007               |  | |12:41:03 [abn]ali_54: sjsjsj     ||
| |  ~~~~~~/\_____/\_/   \___                 |  | |12:41:03 ...                     ||
| | 12:10      12:25      12:40               |  | |  (son 300 mesaj, otomatik kayar)||
| +-------------------------------------------+  | |                [Yeni mesajlar ↓]||
| +--- Yayın bilgileri -----------------------+  | | Hız 142/dk · 300 mesaj           ||
| | Başlık  ........................ (3 satır)|  | +---------------------------------+|
| | Kategori · İzleyici · Yayın süresi        |  |                                    |
| | Dinlenen 3 sa 05 · Bugün 4.812 mesaj      |  |                                    |
| +-------------------------------------------+  |                                    |
| +--- Bu yayıncının anları (bugün) ----------+  |                                    |
| | #006 12:41  4,2x oha×142   ✓PDF ✓yorum ⏳ |  |                                    |
| +-------------------------------------------+  |                                    |
```
1920x1080: sol sütun grafik 260 px yükseklik; chat paneli 520 px ve yükseklik ekranı doldurur; anlar listesi 6 satır görünür. Dar (S) pencerede chat sağda 436 px sabit kalır, sol sütun daralır (grafik etiketleri seyrelir).

### 5.1.1 Canlı chat (`ChatAkisi`)
- Son **300** mesaj bellekte; fazlası baştan düşer. Her satır (`ChatSatiri`): `[saat mono 12 yazi3] [rozetler 16 px] [nick renkli 600]: [mesaj]`. Saat `HH:MM:SS` (kapatılabilir Ayarlar'da değil; hep açık).
- **Rozet simgeleri** (`RozetSimgesi`, 16 px, kendi renkli SVG setimiz `arayuz/ikonlar/rozet/`, Lucide stili 1,75 px çizgi + dolgulu renkli kalkan/yıldız; Kick'in kendi görselleri KULLANILMAZ). Tür → ikon → renk:

| Tür (`rozetler[]` değeri) | Lucide tabanı | Renk | Tooltip |
|---|---|---|---|
| `broadcaster` | `video` | `#FF5A5F` | Yayıncı |
| `moderator` | `sword` | `#00C853` | Moderatör |
| `vip` | `gem` | `#E052FF` | VIP |
| `og` | `crown` | `#FFB020` | OG |
| `verified` | `badge-check` | `#53A8FF` | Doğrulanmış |
| `subscriber` | `star` | `#FFD166` | Abone |
| `founder` | `award` | `#FF8A3D` | Kurucu |
| `sub_gifter` | `gift` | `#4DD6C4` | Hediye abone |
| bilinmeyen | `shield` | `#9AA7B2` | (ad ne geliyorsa) |
  Birden çok rozet 2 px arayla dizilir, en çok 3 (fazlası atlanır; tooltip'te hepsi). Aynı ikon seti PDF'lerde ve yorum PNG'lerinde kullanılır (SVG).
- **Emote = "emote hapı" (resim YOK):** Kick emote'ları için resmi görsel yolu olmadığından emote, satır içinde **ad olarak** küçük pill ile gösterilir: zemin `#FFFFFF14`, çerçeve yok, `r_rozet`, yazı `t_kucuk` 12/600 `yazi` (mono DEĞİL), iç boşluk 2x8, satır yüksekliğinden büyük olmaz, mesajda `KEKW`, `Pog` gibi ham adıyla ("`:`" olmadan). Hover'da hafif parlar (`#FFFFFF22`). Mesajdaki `[emote:id:ad]` kalıbı pill'e çevrilir; bilinmeyen biçim düz metin kalır. Çevrimiçi görsel indirme/önbellek YOK.
- **Unicode emoji** Noto Color Emoji ile renkli, satır içi 1,25 em.
- **Aynı dil her yerde:** arayüz chat'i, `chat_tam.pdf`, `en_cok_yazilanlar.pdf` ve `yorumlar/NN.png` emote'ları aynı pill stilini ve rozet setini kullanır (boyutlar yerel ölçeğe göre; PNG'de pill 40 px yazı, iç boşluk 4x16, zemin `#FFFFFF26`).
- Nick rengi Kick'ten; mesajdaki `@kullanıcı` sarı vurgulanır; yayıncının mesajı `marka_soluk` zeminli satır.
- Satır hover `hover`; satıra sağ tık: "Nick'i kopyala", "Mesajı kopyala". Seçilip kopyalanabilir.
- **Otomatik kayma:** en alttaysa yeni mesaj gelince kayar. Kullanıcı yukarı kaydırırsa otomatik duraklar, alta `Yeni mesajlar ↓ (23)` düğmesi (`sari` çipi) belirir; basınca en alta iner ve kayma sürer. Başlıkta [⏸ Durdur]/[▶ Devam]: durdurunca akış dondurulur (mesajlar arkada birikir, sayı gösterilir), devamda birikenler eklenir.
- Hız: saniyede 60+ mesajda render 10 fps'ye toplu (satır atlamaz, hepsi eklenir). Alt şerit: "142 msj/dk · 300 mesaj gösteriliyor".
- Durumlar: yükleniyor (8 iskelet satır) · çevrimdışı: son yayının son 300 mesajı soluk gösterilir, üstte "RRaenee çevrimdışı — son yayının son mesajları" · dinleyici kapalı: "Dinleyici kapalı. Chat akışı için dinlemeyi başlat." [Başlat] (son kayıtlar yine gösterilir) · boş (yeni yayıncı): "Henüz mesaj yok. Yayın başlayınca burada akar." · hata: bordo panel.

### 5.1.2 Mesaj hızı grafiği (`HizGrafigi.buyuk`)
- Üstte segment: `30 dk` · `2 sa` · `Bugün` (varsayılan 2 sa). Kovalar: 30 dk=30 sn, 2 sa=2 dk, Bugün=10 dk. Y ekseni msj/dk, 4 yatay ızgara çizgisi `cizgi`, sol etiketler `t_kucuk`.
- Çizgi `sari` 2 px, altı %15 dolgu; kesikli `yazi3` çizgi = o yayının "normal hızı".
- **Yakalanan anlar** çizgi üstünde `marka` dikey çizgi + sarı elmas + `#006`; gerçek ✓ yeşil kenar, sahte soluk. Tıklayınca: sağdaki "Bu yayıncının anları" listesinde o satır seçilir/kayar ve Olay Detay açılır düğmesi çıkar (çift tık = Olay Detay). Üzerine gelince tooltip: "#006 · 12:41:07 · 4,2x · oha ×142".
- Fare imleci dikey çizgi + tooltip: "12:38 · 142 msj/dk". Yayın olmayan aralıklar çapraz taramalı gri "Yayın yok".
- Boş/az veri: grafik eksenleri yine çizilir, ortada "Bu aralıkta mesaj yok" (hiçbir zaman "veri yok").

### 5.1.3 Diğer bölümler
- **Yayın bilgileri:** başlık (3 satır), kategori, izleyici (güncel + tepe), yayın başlangıç saati ve süresi, dinleme süresi, bugünkü mesaj/an sayısı. Çevrimdışıysa: son yayın bitişi, süresi, bugünkü toplamlar.
- **Bu yayıncının anları:** `OlaySatiri` kompakt biçimde (bugün; "Dün" ayracıyla önceki 20); tıklayınca Olay Detay.
- **[Kick'te aç ↗]:** canlıysa `https://kick.com/<ad>`, değilse `https://kick.com/<ad>/videos` açar (üst sağ, ikincil düğme).

---

## 6. Olaylar (F2)

### 6.1 Düzen — 1280x800
```
| Olaylar                                                                           |
| [🔎 Mesajlarda ara...        ] [Tarih: Bugün v] [Yayıncı v] [Etiket v] [Puan 3–∞ v]|
|                              Sırala: [Yeni → eski v]            [≣ Tablo|▦ Kart]   |
|-----------------------------------------------------------------------------------|
| No    Yayıncı   Saat      Puan  VOD     En çok yazılanlar       Dosyalar   Etiket ⋯|
| #006  RRaenee   12:41:07  4,2x  1:02:00 [oha ×142][ahaha ×60]   ✓ ✓ ⏳ ✓   [Gerçek]|
|       klip: 2 · pencere 1.204 mesaj                                                |
| #005  Elraenn   11:10:44  3,1x  —       [HYPERCLAP ×90] +3      ✓ ✓ ⏳ ✓   [Sahte..]|
| ...                                                                               |
|-----------------------------------------------------------------------------------|
| 9 olay · 3 gerçek · 1 sahte · 5 etiketsiz · 8 kesit bekliyor    toplam 4,2 GB     |
```
Tablo satır yüksekliği 64 (iki satırlı hücre: ana + ikincil `t_kucuk`). 1920x1080: ikincil bilgi sütunlara yayılır, satır 56, tek satır; fazladan sütunlar: "Klip", "Pencere mesajı", "Güç çubuğu".

### 6.2 Filtre çubuğu (`FiltreCubugu`)
- **Arama**: 320 px, `search` ikonu, yer tutucu "Mesajlarda ara (ör. oha)". Yazarken 250 ms sonra olayların chat penceresinde/en çok yazılanlarında arar; eşleşen olaylar kalır ve eşleşen metin sarı vurgulanır. `Ctrl+F` odaklar, `Esc` temizler.
- **Tarih aralığı**: açılır: `Bugün`, `Dün`, `Son 7 gün`, `Son 30 gün`, `Tümü`, `Özel aralık…` (iki takvim). Seçim çip olarak görünür.
- **Yayıncı**: çoklu seçim kutusu (onay kutulu liste + canlı nokta).
- **Etiket**: `Hepsi · Etiketsiz · Gerçek · Sahte`.
- **Puan aralığı**: açılır içinde iki kutu/kaydırıcı "En az [3,0]x · En çok [∞]". Hızlı çipler: `5x+`, `10x+`.
- Aktif filtreler çubuk altında silinebilir çipler (`Yayıncı: RRaenee ✕`), sağda `Filtreleri temizle`. Çubuk dar ise çipler 2. satıra sarar.
- **Sıralama**: `Yeni → eski` (varsayılan), `Eski → yeni`, `Puan ↓`, `Puan ↑`, `Yayıncı A-Z`; tablo başlığına tıklama da aynısını yapar (ok `sari`).
- **Görünüm anahtarı** `table-2`/`layout-grid`; tercih kalıcı.

### 6.3 Tablo sütunları ve genişlik kuralları
| Sütun | Genişlik | Kural |
|---|---|---|
| No | 64 sabit | mono `#006` |
| Yayıncı | 140 min, esnek | küçük avatar + ad, `…` + tooltip |
| Saat | 88 sabit | mono `12:41:07`; başka günse altında tarih |
| Puan | 80 sabit | mono, sağa hizalı, ≥10x `sari` + `flame` |
| VOD | 80 sabit | `1:02:00`; bilinmiyorsa `Bilinmiyor` (tooltip: "Yayın başlangıcı kaydedilmedi") — "—" değil |
| En çok yazılanlar | esnek (≥200) | en çok 3 çip `oha ×142`, sığmayana `+4` çipi (tooltip hepsini listeler) |
| Dosyalar | 132 sabit | 5 ikon: PDF `file-text`, yorum `images`, kesit `clapperboard`, taslak `film`, meta; durum renkleri §7.4; hover tooltip "Kesit bekleniyor" |
| Etiket | 150 sabit | `Gerçek ✓` / `Sahte: sebep…` (en çok 20 kr.) / etiketsiz → iki küçük ikon düğme (`thumbs-up`, `thumbs-down`) |
| Eylem | **120 sabit, sağa yapışık** | [Kick'te aç ↗] (36 ikon), [Klasörü aç] (36 ikon), [⋯] (36): metinli düğme YOK, hepsi ikonlu + tooltip → kesilme olmaz |

Dar ekranda (S, tablo genişliği < 1000): "VOD", "Dosyalar" **ikincil satıra iner** (satırın altında `t_kucuk`: `VOD 1:02:00 · ✓PDF ✓yorum ⏳kesit`), "Puan" yan yana kalır. Öncelik sırası (hiç düşmeyecekler): No, Yayıncı, Saat, Puan, Etiket, Eylem.
Satır hover'da `hover`; seçili `secili`; tıklayınca (tek tık) satır seçilir, çift tık / Enter → Olay Detay. Klavye: ↑↓ gez, G gerçek, S sahte, K Kick'te aç, O klasörü aç.

### 6.4 Etiketleme
- [Gerçek] anında kaydolur; toast "#006 Gerçek olarak işaretlendi" + [Geri al] (8 sn).
- [Sahte] → sebep penceresi (440 px): üstte "#006 neden sahte?"; "Sık kullanılanlar" çipleri (kullanıcının eski sebepleri, sıklığa göre; varsayılan: `Yayına giriş/selamlaşma`, `Raid`, `Abone yağmuru`, `Çekiliş/komut`, `Bot/spam`, `Emote spamı`); "Başka sebep" kutusu; [Vazgeç] [Sahte Olarak Kaydet] (boşsa "Sebepsiz Kaydet").
- Etiket rozetine tıklama: menü `Gerçek yap · Sahte yap… · Etiketi kaldır`.

### 6.5 Kart görünümü
> v2.1: kart 320x296, kapak 72x128, `KesitCipi`, onay kutusu; yorum önizleme şeridi kalkar → **§16.2**. Tabloya Seç/Kapak/Kesit sütunları, toplu "Kesitleri Al" çubuğu ve Kesit filtresi de §16.2'dedir (Dosyalar sütunu 4 ikon / 108 px olur).
Izgara: S 2, M 3, L 4 sütun. `OlayKarti` (kart ~320x260): üstte `#006` + yayıncı + saat + puan (sağda `t_sayi_l` sarı); ortada `HizGrafigi` mini (olay ±60 sn, olay çizgisi); en çok yazılanlar 3 çip; yorum görselleri küçük önizleme şeridi (3 PNG); altta dosya durumu ikonları, etiket, eylem ikonları. Tıklayınca Olay Detay.

### 6.6 Alt çubuk (toplu bilgi, 40 px, sabit)
`9 olay · 3 gerçek · 1 sahte · 5 etiketsiz · 8 kesit bekliyor · 14 dosya hazır · Toplam 4,2 GB`. Filtre uygulanıyorsa "(filtreli)" ve sağda "Tümü: 41 olay". Kesit bekleyen sayısı tıklanınca "Kesit bekleyenler" filtresini uygular.

### 6.7 Durumlar
| Durum | Metin / görünüm |
|---|---|
| Yükleniyor | 6 iskelet satır |
| Boş (bu aralıkta olay yok) | `BosDurum("list-checks", "Bu aralıkta olay yok.", "Dinleyici çalışırken yakalanan anlar burada görünür.", [Tarihi genişlet: Son 7 gün])` |
| Filtre sonucu boş | "Filtreye uyan olay yok." [Filtreleri temizle] |
| Arama sonucu boş | "'{metin}' geçen olay bulunamadı." |
| Hata | HataPaneli "Olay listesi okunamadı." [Tekrar dene] |
| Yeni olay | satır en üstte `sari_soluk` 3 sn; liste kaydırılmışsa üstte "1 yeni olay ↑" çipi |

---

## 7. Olay Detay (F2)
Yol: "Olaylar › #006 · RRaenee". Alt+← / Esc geri.

### 7.1 Düzen — 1280x800
```
| ‹ #006 RRaenee   12:41:07   [4,2x]  VOD 1:02:00   [etiket: Gerçek ✓ v]             |
| [Kick'te aç ↗] [Klasörü aç] [Kesit ekle]            [👍 Gerçek] [👎 Sahte…]  [⋯]   |
|-----------------------------------------------------------------------------------|
| SOL (içerik %58)                               | SAĞ (%42)                          |
| +-- Olay çevresi hız (±60 sn) ----------+      | +-- Dosyalar --------------------+|
| |   ........ /\  <|olay anı|             |      | | ✓ chat_tam.pdf        (aç)     ||
| | -60s        0            +60s          |      | | ✓ en_cok_yazilanlar.pdf        ||
| +-----------------------------------------+     | | ✓ yorumlar/ (8 PNG)            ||
| +-- En çok yazılanlar ----------------+         | | ✓ meta.json                    ||
| | 1  oha                       ×142 ▇▇▇▇▇▇ |    | | ⏳ kesit bekleniyor            ||
| | 2  ahaha                      ×60 ▇▇▇   |     | |    [Kesit ekle: sürükle-bırak] ||
| | 3  :kekw:                     ×41 ▇▇    |     | | ✓ tepki.mp4   ✓ ses (m4a, wav)||
| +-----------------------------------------+     | | ✓ taslak.mp4                   ||
| +-- Yorum görselleri ----[Yenile ⟳]------+      | +--------------------------------+|
| | [01][02][03][04]  (şeffaf, dama zemin)  |     |                                   |
| | [05][06][07][08]                        |     |                                   |
| +-----------------------------------------+     |                                   |
| +-- Chat (olay ±60 sn) -----------------------------------------------------------+|
| | 12:40:07 ... ———— 12:41:07 OLAY ANI ———— ...                                      ||
```
**Güncel yerleşim (S ve M, 2026-11-25 — yukarıdaki çizimin yerine geçer; chat 1280x800'de ilk ekranda görünsün diye):** üstte iki sütun yan yana: SOL = oynatıcı kartı + kesit durum kartı (§16.3), SAĞ = Chat (olay ±60 sn), sol sütunla aynı yükseklikte (~656 px; içte kendi kaydırması). Hız grafiği, en çok yazılanlar, yorum görselleri, dosyalar ve izleyici klipleri bunların ALTINDA, sırayla tam genişlikte ya da iki sütun (sol: grafik + en çok yazılanlar + yorumlar; sağ: dosyalar + klipler). Ölçü (1280, kullanılabilir 1000): sol 576, sağ 408, boşluk 16. Chat başlığı: solda "Chat (olay ±60 sn)", sağda arama kutusu 90-220 px esnek (yer daralınca kısalır, kesilmez; en az 90 px, yer yoksa yalnız `search` ikonu). L'de (≥1400) 3 sütunlu düzen §16.3.2 aynen kalır. Sayfa kaydırılır.

### 7.2 Başlık
`#006` (`t_mono`) · yayıncı avatarı+adı (tıklayınca Yayıncı Detay) · tarih+saat · **puan** `t_sayi_xl` sarı ("4,2x", altında 12 px "normalin 4,2 katı") · VOD "1:02:00" ([Kopyala], tooltip "Kick VOD'unda bu dakikaya git") · etiket rozeti. Tür `klip` ise "Klip yoğunluğu" etiketi.
Düğmeler (soldan): **[Kick'te aç ↗]** (ikincil; resmi VOD bağlantısı olmadığından: yayın canlıysa kanal sayfasını `kick.com/<ad>`, değilse kanalın Videolar sayfasını `kick.com/<ad>/videos` açar), yanında `t_mono` etiket **"VOD'da 8:34:31"** + küçük [Kopyala] (kullanıcı VOD'da elle o dakikaya gider; tooltip "Kick'te Videolar'dan yayını aç, bu zamana git"), **[Klasörü aç]** (ikincil, `folder-open`), **[Kesit ekle]** (kesit yoksa birincil kırmızı, varsa ikincil "Kesiti değiştir"), sağda **[Gerçek]**/**[Sahte…]** (§6.4), `⋯` (Olayı yeniden üret, Etiketi kaldır).
Önceki/sonraki olay: `‹ #005` `#007 ›` (Alt+←/→ gün içi gezinti değil; `[`/`]`).

### 7.3 Bölümler
- **Hız grafiği** (`HizGrafigi.olay`): olay ±60 sn, 1 sn kovalar, olay anı dikey `marka` çizgi + "OLAY ANI"; kesit penceresi (−25 / olaya göre değişen bitiş, 20–45 sn) açık gölgeli bant ("kesit penceresi"); normal hız kesikli çizgi; tıklayınca chat o saniyeye kayar.
- **En çok yazılanlar:** sıra, metin (varyasyonlar birleşik), adet `×142` mono, orantılı çubuk `sari`; ilk 10; tıklayınca chat'te o mesajları vurgular; her grupta 2 örnek mesaj (`ChatSatiri`) açılır.
- **Yorum görselleri:** 4 sütun önizleme ızgarası (dama zemin: şeffaflık belli olsun), her kutu 16:5 oranında; üzerine gelince "Büyüt" ve "Kopyala (yol)". Üstte `[Yenile ⟳]` = **aynı havuzdan yeniden seç** (7-8 yeni yorum, eskisini `yorumlar_onceki/`ye alır; onay gerekmez, toast "Yorumlar yeniden seçildi · Geri al"); tek görsel üzerinde `shuffle` = sadece onu değiştir. Küfür/kişisel bilgi içerenler listede çıkmaz. Maskeli nick ayarı (§8.4) ön izlemede görünür.
- **Chat (±60 sn):** `ChatAkisi` salt okunur kipte; olay anı satırı `marka_soluk` zeminli çizgi + "OLAY ANI 12:41:07"; yoğun saniyeler solda ince `sari` ısı çubuğu; kaydırma otomatik olay anına konumlanır; "Olay anına git" düğmesi; arama (Ctrl+F) bu pencerede; küfür/kişisel bilgi içeren mesaj `uyari_soluk` zemin + ⚠ çipi "küfür" / "kişisel bilgi".

### 7.4 Dosya kontrol listesi (`DosyaDurumu`)
> v2.1: oynatıcı (Kesit · Geniş · Tepki · Taslak), kesit durum kartı, izleyici klipleri ve yeni yerleşim (1280/1920) → **§16.3**; listeye `kesit_genis.mp4`, `kapak.jpg`, `klipler/` eklenir (§16.3.7). Otomatik kesit açıkken "Kesit bekleniyor…" metni ve sürükle-bırak alanı yalnız başarısız/kapalı/yok durumunda görünür.
Her satır 44 px: durum ikonu · ad · açıklama (`t_kucuk`) · boyut · [Aç] (tıklayınca `xdg-open`; satırın tamamı tıklanır). Satır sırası:
`chat_tam.pdf` · `en_cok_yazilanlar.pdf` · `yorumlar/` (8 PNG; tıklayınca klasör) · `meta.json` · `kesit.mp4` · `tepki.mp4` · `ses_ham.m4a` + `ses_kurgu.wav` (tek satır "Sesler") · `taslak.mp4`.

| Durum | İkon / renk | Metin |
|---|---|---|
| hazır | `check-circle-2` yeşil | "Hazır · 412 KB" |
| üretiliyor | `loader-2` mavi dönen | "Hazırlanıyor…" |
| bekleniyor | `hourglass` mavi | kesit: "Kesit bekleniyor. Kick'te klip al, indirilenler klasörüne gelince otomatik sorulur." + sürükle-bırak alanı |
| beklemede (kesite bağlı) | `hourglass` gri | tepki/sesler/taslak: "Kesit eklenince hazırlanır" |
| hata | `x-circle` `#FF7A90` | "Üretilemedi: {kısa neden}" + [Tekrar üret] + [Ayrıntı] |
| yok | `alert-circle` turuncu | "Dosya bulunamadı. [Yeniden üret]" |

**Kesit ekleme alanı** (kesit yokken satırın altında açık, 96 px, kesikli `cizgi_guclu` çerçeve, `upload` ikonu): "Klibi buraya sürükle ya da [Dosya seç]". Sürüklerken çerçeve `sari`, "Bırak, #006'ya eklensin". Bırakınca dosya kopyalanır (`kesit.mp4`), satırlar sırayla `üretiliyor` → `hazır`. Geçersiz dosya: "Bu dosya video değil (.mp4 olmalı)." Zaten kesit varsa değiştirmek onay ister: "Mevcut kesit yedeklenip yenisi kullanılsın mı?".
Üstte ilerleme: "6/9 hazır" ince çubuk.

### 7.5 Durumlar
Yükleniyor: bölüm iskeletleri · Olay bulunamadı (klasör silinmiş): `BosDurum("alert-circle","Bu olayın klasörü bulunamadı.","Klasör taşınmış ya da silinmiş olabilir.",[Olaylar'a dön])` · Chat penceresi okunamadı: bölüm içi HataPaneli [Tekrar dene] · Üretim sürerken sayfa canlı güncellenir (2 sn).

---

## 8. Klip Eşleştirme Diyaloğu (F2)
Tetik: izlenen klasöre (varsayılan `~/Downloads`, `~/İndirilenler`) olaydan sonraki 30 dk içinde yeni `.mp4` indi (indirme bitince; `.part`/`.crdownload` atlanır). Uygulama açıksa pencere öne gelmeden **diyalog** açılır; arka plandaysa sistem bildirimi + zil kaydı + tepsi, pencere açılınca diyalog beklemede görünür. Sıra: birden çok klip kuyruğa girer, başlıkta "1/2".

```
+--- Yeni klip bulundu ----------------------------------------------[1/2]---+
| ~/Downloads'a yeni klip indi — bu klip hangi olaya ait?                       |
| +----------+  RRaenee_clip_2h4k.mp4                                          |
| | küçük    |  0:30 · 1080p60 · 38 MB · 2 dk önce indi                        |
| | resim    |  [▶ Önizle]  (varsayılan oynatıcıda açar)                       |
| +----------+                                                                 |
| Olası olaylar (en yakın önce):                                               |
| (•) #006 RRaenee 12:41:07 · 4,2x · klip indirmeden 3 dk önce    [önerilen]  |
| ( ) #005 RRaenee 12:20:51 · 3,1x · 24 dk önce                                |
| ( ) #004 Elraenn 12:02:14 · 5,0x · 42 dk önce                                |
|                                                                              |
| [Hayır, bu klip değil]   [Başka olay seç…]        [Evet, #006'ya ait]       |
+------------------------------------------------------------------------------+
```
- 560 px, `r_diyalog`. Önizleme küçük resmi (ffmpeg ile klip ortasından kare, 16:9, 160x90). Küçük resim yoksa `film` ikonu.
- Olası olaylar: **yalnızca zamana göre** (dosya adından kanal/zaman çıkarılamaz). İndirme bitiş zamanı olaydan sonraki 30 dk içindeyse aday; olay zamanı ile indirme zamanı farkı en küçük olan üstte ve "önerilen". Her satırda "indirmeden 3 dk önce" farkı yazar. Radyo seçimi ↑↓.
- **[Evet, #006'ya ait]** (birincil; Enter): dosya `kesit.mp4` olarak olay klasörüne taşınır/kopyalanır (orijinal Downloads'ta kalır), toast "Kesit #006'ya eklendi. Hazırlanıyor…" + [Detayı aç].
- **[Başka olay seç…]**: tüm bugünkü olayların aramalı listesi.
- **[Hayır, bu klip değil]**: klip bir daha sorulmaz ("Bu klibi bir daha sorma" otomatik). Esc = "Sonra sor" (kuyruğa geri, zilde kalır).
- Hata: taşıma başarısızsa diyalog açık kalır, bordo satır "Klip kopyalanamadı: {neden}. [Tekrar dene]". Olay yoksa: "Son 30 dk'da yakalanan bir an yok. Klip yine de bir olaya eklenebilir." [Olay seç…] [Hayır].

---

## 9. Ayarlar (F2)
Sol alt-menü (200 px, dikey sekme listesi) + sağda kaydırılan bölüm kartları. Alt-menü: `Yayıncılar · Tespit · Görseller · Bildirimler · İndirme klasörleri · Başlangıç · Ağ · Webhook / Tünel`. Üstte arama yok (8 bölüm). Değişiklik varsa altta **sabit kaydetme çubuğu** (56 px, `yukseltilmis`, `golge_1`): "Kaydedilmemiş değişikliklerin var" [Vazgeç] [Kaydet]; Ctrl+S. Değişen alanın solunda `sari` nokta. Çıkışta sorar: "Kaydedilmemiş değişikliklerin var." [Vazgeç ve çık] [Kaydet] [Geri dön]. Kaydedince: "Ayarlar kaydedildi." (dinleyici yeniden başlatma gerekiyorsa toast'ta [Şimdi yeniden başlat]; eşikler sıcak: "Yeni eşikler bir sonraki olaydan itibaren geçerli.")

```
| Ayarlar                                                                           |
| +-------------+ +-----------------------------------------------------------------+|
| | Yayıncılar  | | YAYINCILAR                                                      ||
| | Tespit      | |  (E) Elraenn      kick.com/elraenn   Kick ✓ doğrulandı  [Çıkar] ||
| | Görseller   | |  (R) RRaenee      ...                                           ||
| | Bildirimler | |  [ kick.com/kullanıcı veya ad ______ ]  [Ekle]                  ||
| | İndirme kl. | |                                                                 ||
| | Başlangıç   | |                                                                 ||
| | Ağ          | |                                                                 ||
| | Webhook     | |                                                                 ||
| +-------------+ +-----------------------------------------------------------------+|
```
1920x1080: aynı, içerik kartı en çok 960 px, ortada-solda; sağda boş bırakılır (formlar uzatılmaz).

### 9.1 Yayıncılar
Liste satırı (56 px): avatar · ad · `kick.com/ad` · durum (`Kick ✓ doğrulandı` / `Kick'te bulunamadı`) · canlı rozet · [Çıkar] (tehlike, ikon+metin). Ekle: kutu (kick.com/ ve @ temizlenir, küçük harfe) + [Ekle] → "Kick'te aranıyor…" (≤10 sn) → listeye eklenir, toast "{ad} bulundu ve eklendi". Hatalar kutu altında: "Kick'te '{ad}' adlı kanal bulunamadı. Yazımı kontrol et." · "Kick'e ulaşılamıyor. İnternet ya da proxy'yi kontrol et." · "Bu yayıncı zaten listede." Çıkar onayı: "{ad} listeden çıkarılsın? Eski kayıtları silinmez." Son yayıncı çıkarılamaz: "En az bir yayıncı kalmalı." Her satırda [Yeniden doğrula].

### 9.2 Tespit eşikleri
Üstte segment `Basit | Gelişmiş`. Her ayar: ad (`t_govde_k`), tek cümle açıklama (`t_kucuk`), kontrol (kaydırıcı + sayı kutusu + birim), `rotate-ccw` "Varsayılana dön". Servis `esik_bilgileri()` metinlerini verir.
Basit: **Sıçrama kaç kat olsun?** (`esik_kat`) · **En az mesaj** (`min_mesaj`) · **Olaylar arası bekleme** (`sogume_sn`) · **Önceki kısım** (`once_sn`) · **Sonraki kısım** (`sonra_sn`). Gelişmiş: `pencere_sn`, `taban_dk`, `taban_min_dk`, `taban_max_geri_dk`, `taban_alt_sinir`, `bosluk_sn`, `klip_sonra_sn`, `klip_pencere_sn`, `klip_esik` — üstte turuncu not "Ne yaptığını biliyorsan değiştir."
Doğrulama anında: aralık dışı → çerçeve `#FF7A90` + ✕ + "1 ile 20 arasında olmalı". Altta **canlı önizleme** satırı (kullanıcıya faydalı): "Bu eşikle bugün 9 an bulunurdu (şu an 7)" — `tespiti_calistir(klasor_yaz=False)` ile hesaplanır (isteğe bağlı, yoksa gizli).

### 9.3 Görseller
Tek seçim: **Yorum görsellerinde nick:** `(•) Maskeli (k***23)` `( ) Gerçek nick`; varsayılan maskeli. Yanında canlı önizleme: örnek bir yorum PNG'si (§12.3) seçime göre değişir. Not: "PDF'lerde nick her zaman gerçektir; bu ayar sadece yorum görsellerini ve taslağı etkiler." (CLAUDE: videoda başkasının nicki gizlenebilmeli.)

### 9.4 Bildirimler
Anahtarlar: `Yeni an olunca ses çal` (varsayılan açık; [Sesi dene]) · `Masaüstü bildirimi göster` (varsayılan açık) · `Yeni klip bulununca sor` (açık) · `Yayıncı sessizleşince uyar` (açık). Ses seçimi/ses düzeyi yok (gereksiz); sadece aç/kapa. Beşinci anahtar: `Kesit hazır olunca bildir` (açık) → §16.7.

**Kesit bölümü (v2.1):** Alt menüye `Kesit` eklenir (Tespit'ten sonra; toplam 9 bölüm). İçerik, varsayılanlar ve disk temizleme düğmesi → **§16.6**.

### 9.5 İndirme klasörleri
İzlenen klasör listesi (varsayılan `~/Downloads`, varsa `~/İndirilenler`; var olmayan klasör gri "Bulunamadı"). Her satırda `KopyalaAlani`-benzeri yol (`ElideMiddle`) + [Kaldır]; altta [Klasör ekle…] (QFileDialog). Not: "Olaydan sonraki 30 dakikada bu klasörlere inen .mp4 dosyaları sorulur."

### 9.6 Başlangıç
Anahtarlar: `Bilgisayar açılınca Olay Anı'yı başlat (arka planda, tepside)` · `Açılınca dinlemeyi otomatik başlat` · `Pencereyi kapatınca arka planda çalışsın` (kapatırken sorulan karar burada değişir). Kayıt: `~/.config/autostart/olay-ani.desktop` (sudo yok).

### 9.7 Ağ
`Proxy kullan` anahtarı + adres kutusu (`http://host:port`, doğrulanır) + [Bağlantıyı dene] → "Kick'e ulaşılıyor ✓ (210 ms · proxy)" / "Ulaşılamıyor ✕ — proxy açık mı?". Proxy değişince "Dinleyicinin yeniden başlaması gerekir" toast'ı.

### 9.8 Webhook / Tünel
Kart: **Adres** (`KopyalaAlani`) · **Tünel durumu** rozeti (Açık / Açılıyor / Yeniden açılıyor / Hata / Kapalı) · **Son sağlık testi** "2 dk önce · başarılı" · **Kick tarafı** "Webhook açık ✓ / kapalı" · **Son mesaj** "12 sn önce geldi". Düğmeler: [Adresi test et] · [Tüneli yeniden aç] (onaylı: "Adres değişebilir; Kick'e yeniden girmen gerekebilir.") · [Kick ayarlarını aç ↗]. Adres değiştiyse üstte bant A'nın aynısı satır içinde gösterilir.

---

## 10. Bildirimler: zil ve toast (F2)
**Toast:** sağ altta, 380 px, `yukseltilmis`, `golge_1`, `r_kart`, solda 4 px renkli şerit, simge, başlık+metin, sağda ✕. Tür: başarı (`canli`), bilgi (`bilgi`), uyarı (`uyari`), hata (bordo, otomatik kapanmaz), **yeni an** (`sari`). 6 sn (fareyle durur), en çok 3 üst üste, 180 ms kayarak girer.
**Yeni an toast'ı:**
```
| ▌ ⚡ Yeni an yakalandı · RRaenee                  ✕ |
| ▌ 4,2x · 12:41:07 · oha ×142                      |
| ▌ [Kick'te aç ↗]   [Detay]                        |
```
[Kick'te aç] canlıysa kanal sayfası, değilse Videolar sayfası (VOD zamanı toast'ta "VOD'da 8:34:31" yazar); [Detay] Olay Detay'ı açar; toast gövdesi tıklama = Detay. Pencere kapalı/arka plandaysa sistem bildirimi (`notify-send`, backend) + ses (açıksa).
**Kesit bildirimleri (v2.1):** "#006 hazır — taslak hazır", "Kesit alınamadı: …", "Otomatik kesit duraklatıldı" toast/zil/sistem bildirimi → **§16.7**.
**Zil çekmecesi:** sağdan 380 px, `yukseltilmis`, `golge_2`, 280 ms; başlık "Bildirimler" + [Hepsini okundu yap]; liste son 50, yeni üstte, gün ayracı; satır: tür ikonu, metin, `12 dk önce`, okunmamış sol nokta; tıklayınca ilgili yer (olay → Detay, adres → bant/Webhook ayarı). Türler: yeni an, adres değişti, webhook kapalı, bağlantı, sessizlik, klip bulundu. Boş: "Bildirim yok." Esc/dışına tıklama kapatır.

---

## 11. Çıktı görselleri (backend/medya için spesifikasyon)
Hepsi arayüz renk sisteminin Kick sohbet görünümüne uyarlamasıdır. Font: Inter + Noto Color Emoji (emoji renkli); Kick emote'ları resim DEĞİL, ad yazan "emote hapı" (§5.1.1); rozetler kendi SVG setimiz.

### 11.1 Ortak chat satırı
`[saat] [rozetler] [nick:renkli kalın] [: ] [mesaj]`; saat `HH:MM:SS` mono gri `#667380`; rozet 14-16 px SVG (§5.1.1 tablosu, kendi set); **emote = ad yazan pill (§5.1.1), resim yok**; emoji renkli (Noto Color Emoji); nick rengi Kick'ten (kontrast <4,5:1 ise açılır, §1.1); satır arası 6 px; uzun mesaj hizalı sarar (nick altına girmez, mesaj girintisi sabit).

### 11.2 `chat_tam.pdf`
- A4 dikey, kenar 12 mm, **zemin `#0B0E11` tam sayfa** (arka plan yazdırma açık), seçilebilir metin.
- **Kapak bandı (yalnız 1. sayfa, 38 mm):** solda `#006` + yayıncı adı büyük (22 pt) ; sağda puan `4,2x` sarı büyük; altında: olay saati, VOD `1:02:00`, pencere (−25 / +{bitiş} sn), mesaj sayısı; altta mini hız grafiği (sarı çizgi, olay anı kırmızı dikey çizgi), logo küçük.
- Gövde: Kick chat satırları kronolojik, 10,5 pt; her 10 sn'de ince ayırıcı + saat etiketi (`12:41:10`). **OLAY ANI satırı:** kırmızı `#E8264F` yatay çizgi + "▶ OLAY ANI 12:41:07" `marka_soluk` zeminde.
- İşaretleme: küfür içeren satır `#FF9F4318` zemin + sağda ⚠ çip "küfür"; kişisel bilgi (telefon/adres) `#3A0F1C` zemin + çip "kişisel bilgi" (metin yine okunur ama işaretli). Sayfa altı: "Bu raporda ⚠ işaretli mesajlar videoda kullanılmaz."
- Altbilgi: `Olay Anı · RRaenee · #006 · Sayfa 2/14`, 8 pt `yazi3`. Sayfa kırılımı satır ortasında olmaz.

### 11.3 `en_cok_yazilanlar.pdf`
- Aynı kapak bandı (yayıncı, saat, puan, VOD).
- Gruplar çoktan aza, her grup bir kart (`kart` zemin, `r` 8 mm değil 3 mm): solda sıra no, büyük **"oha ×142"** (16 pt kalın, ×adet mono sarı), sağda adede orantılı sarı çubuk (en uzun = tam genişlik), altında 2-3 örnek orijinal mesaj Kick görünümünde (saat+nick+mesaj+emote), "Bu grupta 142 mesaj · 61 farklı kişi". Gruplar: varyasyon birleşik ("ohaaa", "OHA", "oha!" → oha), gülme, şok, klavye çarpması, olaya özel. İlk sayfada en çok 6 grup; en çok 25 grup, sonrası "+N grup daha".
- İşaretleme aynı (⚠ çipleri).

### 11.4 `yorumlar/NN.png` (01–08)
- **Tuval şeffaf**, yatay boyut içeriğe göre, en çok **940 px**, yükseklik 96–260 px (2 satıra kadar sarar), boyut dikey 1080x1920 videoda ortaya sığar (kenarda 70 px pay).
- İçerik bir Kick chat satırı: rozetler 36 px, nick 40 px/700 renkli, mesaj 40 px/500 beyaz, emote 56 px, saat YOK. Satır arkasında okunurluk için pil: `rgba(11,14,17,0.78)`, `r` 28 px, iç boşluk 24x18, 2 px dış gölge `#00000066`. (Pilsiz saf şeffaf sürüm isteğe bağlı `yorumlar/duz/`.)
- Nick maskeli: ilk karakter + `***` + son 2 karakter: `kullanici23` → `k***23`; ≤3 karakterliyse `k***`. Ayar gerçek ise olduğu gibi.
- Dosya adı `01.png … 08.png`; PNG-24 alfa; 7-8 adet; küfür/kişisel bilgi/hakaret içerenler üretilmez. Önizleme (arayüz) 16:5 kutu içinde ölçeklenir.

### 11.5 `taslak.mp4` (1080x1920, 30 fps, H.264, ses AAC kopya/yeniden kodlama gerekmedikçe kopya)
```
y=0
+--------------------------------+ 
|   (üst boşluk: hook alanı,     |  y 0–420 : sonraki aşamada hook yazısı için rezerve
|    şimdilik boş)               |
|--------------------------------| y=420
|                                |
|   KESİT (16:9 → 1080x608)      |  tam genişlik, ortada; üst alt 0 px boşluk
|                                |
|--------------------------------| y=1028
|  [yorum 1]                     |  yorum bölgesi y 1100–1780 (680 px)
|  [yorum 2]                     |  en çok 5 yorum aynı anda görünür (her biri ~130 px)
|  [yorum 3]  ← düşerek gelir    |
|--------------------------------| y=1800
|   alt güvenli boşluk 120 px    |
+--------------------------------+ y=1920
```
- **Arka plan:** kesitin kendisi 1920 yükseklikte doldurulmuş (cover), gauss blur σ=40, %55 koyulaştırma (`#0B0E11` bindirme), köşelerde hafif vinyet. Ön plandaki kesit keskin.
- **Akış (kullanıcının biçimi):** 0–2 sn **tepki anı** (`tepki.mp4`), 2–~22 sn **olay** (`kesit.mp4`'nin normal akışı), ardından **tepki tekrarı** (tepki döngüsü, süre = yorum sayısı × 0,8 sn + 1 sn ≈ 7 sn). Yorumlar yalnız tepki tekrarında akar.
- **Yorum animasyonu:** her yorum PNG'si bölgenin üstünden (y=1020, opaklık 0) düşer: 280 ms `OutBack` (hafif sıçrama) ile kendi satırına iner, aynı sürede opaklık 0→1. Aralık **0,8 sn** (ilk yorum tepki tekrarının 0,4. sn'sinde). Satırlar yukarıdan aşağı dolar; 5 yorum dolunca yeni gelen en üstte düşer ve eskiler 220 ms ile 1 satır aşağı kayar, en alttaki 180 ms'de solar. Yorumlar ekranın solunda 70 px boşlukla hizalı, her biri hafif farklı yatay kaydırma (0/30 px, `random`) — doğal görünür. Tepki tekrarı bitince tüm yorumlar 300 ms'de solar.
- Taslak son ürün değil; kullanıcı kendi montajını yapar. Ayrıca `taslak_parcalar.json` (zamanlar) yazılması önerilir.

---

## 12. Uygulama simgesi
Kanal logosu tarzı. `olay-ani.svg`, **viewBox `0 0 256 256`**, düz renk, gölge/degrade yok:
1. Zemin: `<rect x="0" y="0" width="256" height="256" rx="56" fill="#E8264F"/>`.
2. **Sarı patlama:** merkez (128,124), 12 sivri uçlu yıldız poligonu, 24 köşe: açı `k·15°` (k=0..23), `k` çift → yarıçap 106 (uç), `k` tek → 74 (çukur); `fill="#FFD166"`. (`x=128+r·cos(a)`, `y=124+r·sin(a)`, ilk uç yukarıda: `a = k·15° − 90°`.)
3. **Konuşma balonu:** lacivert `#0B0E11`, `<rect x="66" y="84" width="124" height="80" rx="26"/>` + kuyruk `<path d="M92 160 L84 196 L128 164 Z"/>` (sol alt). Balon, patlamanın içinde ortalanır.
4. **"!!":** balonda iki ünlem, `#FFD166`: her biri 14 px genişlikte yuvarlak uçlu çubuk (`rx=7`, `x=104` ve `x=138`, `y=98`, yükseklik 36) + altında daire `r=8` (`cy=148`, `cx=111` ve `cx=145`).
Okunabilirlik:
- **256 / 48 px:** tam çizim.
- **32 px:** patlama 8 sivri uca iner (`k` adımı 22,5°), "!!" çubukları 18 px genişliğe kalınlaşır, balon kuyruğu kısalır.
- **16 px (tepsi/başlık):** yalnızca kırmızı zemin + sarı yuvarlak patlama (sivri uç yok, daire r=100) + tek kalın koyu "!" (zemin sarı üstünde); ayrıntı yok.
- **Tepsi:** tek renkli beyaz balon+"!!" varyantı + sağ altta durum noktası (yeşil çalışıyor / gri kapalı / turuncu uyarı / bordo hata). Karanlık ve açık panelde okunur olsun diye beyaz dış çizgi 1 px.
- Kurulum: SVG `~/.local/share/icons/hicolor/scalable/apps/olay-ani.svg` + 16/32/48/256 PNG; `.desktop` `Icon=olay-ani`, `StartupWMClass=olay-ani`, `Name=Olay Anı`.

---

## 13. Erişilebilirlik ve klavye kısayolları
- Tüm yazılar ≥ 4,5:1 (ikincil dahil 7:1). Tab ile bütün öğeler gezilir; odak halkası sürekli görünür. Her ikon-düğmede `accessibleName` ve tooltip. Rozet/hata/uyarı renge ek olarak ikon+yazı taşır. Pencere ölçeği: Ctrl + `+`/`-`/`0` (%90–130).
- Hareket kısıtlı (§1.5); yanıp sönen öğe yok (nabız ≥ 2 sn).

| Kısayol | İş |
|---|---|
| Ctrl+1 / 2 / 3 | Ana Ekran / Olaylar / Ayarlar |
| Ctrl+Enter | Dinlemeyi başlat/durdur (durdurma onay ister) |
| Ctrl+B | Bildirimler |
| Ctrl+F | Aramaya odaklan (Olaylar, Olay Detay chat) |
| Ctrl+S | Ayarları kaydet |
| Ctrl+K | Hızlı git (yayıncı ya da olay no yaz: "rraenee", "#006") |
| F5 | Yenile |
| Alt+← / Esc | Geri / panel-diyalog kapat |
| ↑ ↓ Enter | Listede gez / aç |
| G / S | Seçili olayı Gerçek / Sahte yap |
| K / O | Seçili olay: Kick'te aç / Klasörü aç |
| `[` `]` | Olay Detay: önceki / sonraki olay |
| Boşluk | Yayıncı Detay: chat durdur/devam |
| Ctrl+Q | Çık |

---

## 14. Türkçe metin rehberi
Ton: kısa, doğrudan, "sen" dili, teknik terim yok (webhook yerine yeri geldiğinde "adres"). Büyük/küçük: düğmeler Başlık Biçimi ("Dinlemeyi Başlat"), diğerleri cümle düzeni.

**Düğmeler:** Dinlemeyi Başlat · Dinlemeyi Durdur · Tekrar Dene · Ayrıntı · Kopyala · Kopyalandı ✓ · Kick'te aç · Klasörü aç · Kesit ekle · Dosya seç · Gerçek · Sahte… · Sahte Olarak Kaydet · Sebepsiz Kaydet · Geri al · Vazgeç · Kaydet · Çıkar · Ekle · Yenile · Yeniden seç · Güncelledim · Kick ayarlarını aç · Adresi test et · Bağlantıyı dene · Tünel'i yeniden aç · Hepsini okundu yap · Filtreleri temizle · Evet, #006'ya ait · Başka olay seç… · Hayır, bu klip değil.

**Durumlar:** Dinliyor · Dinlenmiyor · Açılıyor… · Hata · Canlı · Çevrimdışı · Sessiz · Bağlantı yok · Hazır · Hazırlanıyor… · Kesit bekleniyor · Üretilemedi.

**Boş durumlar:**
- Olay yok: "Bu aralıkta olay yok. Dinleyici çalışırken yakalanan anlar burada görünür."
- Bugün an yok (şerit): "Bugün henüz an yakalanmadı."
- Yayıncı yok: "Henüz yayıncı eklemedin. Ayarlar'dan ekle."
- Chat boş: "Henüz mesaj yok. Yayın başlayınca burada akar."
- Bildirim yok: "Bildirim yok."
- Yeni yayıncı: "{ad} henüz dinlenmedi. Yayına girince burada görünür."
- Çevrimdışı kart: "{ad} çevrimdışı — son yayın 3 saat önce · bugün 4.812 mesaj, 5 an".

**Hatalar ve uyarılar (tam metin):**
- "Webhook adresi değişti — Kick'e yeni adresi girmezsen mesaj gelmez."
- "Kick'ten ilk mesaj bekleniyor… (0:42)"
- "Hâlâ mesaj gelmiyor. Adresi doğru yapıştırdığından ve Kaydet'e bastığından emin ol."
- "Adres doğrulandı, mesajlar geliyor ✓"
- "{ad} canlı ama 2 dk'dır mesaj gelmiyor. Adres değişmiş ya da Kick'te webhook kapanmış olabilir."
- "Kick webhook'u kapatmış. Mesaj gelmiyor."
- "İnternete ulaşılamıyor. Telefon proxy'si açık mı? ({proxy})"
- "Dinleme durursa o sürede gelen mesajlar kaydedilmez. Durdurulsun mu?"
- "Klasör bulunamadı: {yol}" · "Bu dosya video değil (.mp4 olmalı)." · "Olay listesi okunamadı." · "Klip kopyalanamadı: {neden}."
- "Kaydedilmemiş değişikliklerin var."
- "{ad} listeden çıkarılsın? Eski kayıtları silinmez." · "En az bir yayıncı kalmalı."
- Yükleme uzadı: "Biraz uzun sürüyor…"
- Toast: "Yeni an yakalandı · RRaenee · 4,2x · 12:41:07" · "#006 Gerçek olarak işaretlendi" · "Yorumlar yeniden seçildi" · "Kesit #006'ya eklendi. Hazırlanıyor…" · "{ad} bulundu ve eklendi" · "Ayarlar kaydedildi."

**Otomatik kesit metinleri (v2.1):** düğmeler, durum çipleri, hata nedenleri, oynatıcı, diyalog, ayarlar, bant ve toast metinlerinin tam listesi → **§16.9**.

**Sayaç açıklamaları (tooltip):** Mesaj bugün: "Bugün kaydedilen toplam mesaj." · Kayıp: "Kick'in bize ulaştıramadığı tahmini mesaj oranı." · Puan: "Chat hızı o yayının normalinin kaç katına çıktı." · Normal hız: "Son 10 dakikanın ortalama mesaj hızı."

---

## 15. Backend'den beklenen yeni/ek veriler (frontend bu alanları bekler)
Mevcut `servis_api.md` alanlarına ek (hepsi diskten/Kick'ten, dinleyiciden bağımsız okunabilir):

**Genel:** `mesaj_bugun_disk` (bugünkü JSONL'lerin toplamı), `mesaj_dun`, `kayip_orani` (0–1), `dakika_toplam_mesaj` (son 1 dk, tüm yayıncılar), `tunel.son_mesaj_sn_once`, `tunel.adres_dogrulama` (`bekliyor|dogrulaniyor|zaman_asimi|cozuldu`), `ilk_mesaj_zamani_adres_sonrasi`, `yayinci_sessiz_sn` (her yayıncıda canlıysa).

**Yayıncı (her biri):** `baslik`, `kategori`, `izleyici`, `izleyici_tepe`, `kucuk_resim_url` + yerel önbellek yolu, `yayin_baslangic`, `son_yayin_bitis`, `son_yayin_sure_sn`, `bugun_mesaj`, `bugun_an_sayisi`, `son_an` {no, tarih, zaman, puan}, `hiz_30dk[60]` (30 sn kovalar, diskten), `hiz_2sa[60]` (2 dk), `hiz_bugun[]` (10 dk), `hiz_bugun_saatlik[24]`, `yayin_araliklari[]` (grafikte "yayın yok" için), `kick_dogrulandi` (bool), `avatar_url`. Çağrı: `yayinci_ozet(ad)` ve `hiz_serisi(ad, aralik)`.

**Chat:** `chat_son(ad, n=300)` ve canlı akış `chat_akisi_oku(ad, konum)` → mesajlar `{id, zaman, nick, nick_renk, rozetler[] (broadcaster|moderator|vip|og|verified|subscriber|founder|sub_gifter), mesaj, parcalar[{tur:"metin|emote|emoji", metin}] (emote: metin = ad), isaret:{kufur, kisisel}}`; emote resmi/önbelleği YOK. Olay penceresi: `olay_chat(tarih, no, once=60, sonra=60)` (+ aynı alanlar).

**Olay (ek alanlar):** `dosyalar` = `{ad: {durum:"hazir|uretiliyor|bekleniyor|beklemede|hata|yok", boyut, yol, hata_mesaji}}` (chat_tam.pdf, en_cok_yazilanlar.pdf, yorumlar, meta.json, kesit.mp4, tepki.mp4, ses, taslak.mp4), `yorumlar[]` (PNG yolları, her biri kaynak mesaj kimliğiyle), `en_cok_yazilanlar` 10'a çıkar + `ornekler[]` + `farkli_kisi`, `hiz_serisi_olay[121]` (±60 sn, 1 sn), `pencere_baslangic/bitis`, `kick_url` (canlıysa kanal, değilse `/videos`), `vod_etiket` ("8:34:31"), `klip_bekliyor` (bool), `isaretli_mesaj_sayisi`. Komutlar: `yorumlari_yenile(tarih, no, sadece=None)` (geri al için eskiyi yedekler), `olayi_yeniden_uret(tarih, no, dosya=None)`, `kesit_ekle(tarih, no, yol)` (kopyalar → `kesit.mp4`, üretimi başlatır), `olay_ilerleme(tarih, no)`, `olay_ara(metin, filtreler)` (chat/en çok yazılanlarda), `olay_filtre(tarih_aralik, yayincilar, etiket, puan_min, puan_max, siralama)`, `olay_toplam_boyut()`.

**Klip izleme:** olay akışı türü `klip_bulundu` `{dosya, boyut, sure_sn, cozunurluk, kucuk_resim, indi_zamani, adaylar:[{tarih, no, yayinci, saat, puan, fark_sn, onerilen}]}`; komutlar `klip_eslestir(dosya, tarih, no)`, `klip_yoksay(dosya)`, `klip_sonra(dosya)`.

**Ayarlar (ek):** `bildirim: {ses, masaustu, klip_sor, sessizlik_uyar}`, `indirme_klasorleri[]`, `baslangic: {oturumda_baslat, dinlemeyi_baslat, arka_planda}`, `gorsel: {nick: "maskeli|gercek"}`, `tespit_onizleme(esikler)` (bu eşikle kaç an), `adres_kontrol()` sonucu genişletilir (adres sonrası ilk mesaj zamanı), `bildirim_akisi` türü `klip_bulundu`. Tüm sayısal alanlar sayı, zamanlar unix saniyesi (float); `None` yerine anlamlı varsayılan (0, boş liste) — arayüz asla "veri yok" göstermez.

**Otomatik kesit (v2.1):** `KesitDurumu`, `KuyrukOzeti`, `MotorDurumu`, `KlipKaydi`, `DiskKullanimi`, kesit ayarları ve komutlar → §16.10.

---

## 16. Otomatik kesit (v2.1)

Karar (CLAUDE.md "OTOMATİK KESİT KARARI"): her olayda video kesiti arka planda kendiliğinden iner. İndirme olaydan 10 sn sonra başlar; tek indirme, güç puanı yüksek olan önce, kuyruk kalıcı; saatte en çok 20 indirme; 403/429/Cloudflare = 30 dk bekle; 3 üst üste engel = motor duraklar. Chat dinlemeyi etkilemez. Kullanıcı için anlamı: olayı açınca kesit, kapak ve taslak çoğunlukla hazırdır; elle klip alma YEDEK yoldur (§7.4, §8 aynen durur).

Bu bölüm §6, §7, §4, §2.3, §3.3, §9, §10, §14, §15'e eklenir; çelişki olursa **bu bölüm esastır**. Renk/ölçü/yazı değerleri §1'den; yeni renk tokenı YOKTUR. Kesilme/taşma kuralları §2.5 aynen geçerlidir.

### 16.0 Yeni bileşenler, ikonlar, gezinti

| Bileşen | Sahip | Tanım |
|---|---|---|
| `KesitCipi(durum: KesitDurumu, boyut="satir"\|"buyuk")` | F2 | Kesit durum çipi, ayrıntı §16.1. F1 de Ana Ekran'da kullanabilir |
| `KapakKucuk(yol, boy)` | F2 | 9:16 kapak küçük resmi (köşe `r_kucuk`), durum yer tutucuları dahil (§16.2) |
| `Oynatici` + `OynaticiKontrol` + `SegmentSecici` | F2 | QtMultimedia oynatıcı (§16.3) |
| `KesitDurumKarti` | F2 | Olay Detay sağ üst kartı (§16.3.4) |
| `KlipSatiri`, `KlipListesi` | F2 | İzleyici klipleri (§16.3.6) |
| `PencereDiyalogu` | F2 | "Pencereyi değiştirip al" (§16.3.5) |
| `KuyrukKarti` | F1 | Ana Ekran "İndirme kuyruğu" (§16.4) |
| `MotorCipi` | F2 | Üst çubuk "Kesit" çipi + paneli (§16.5); üst çubuk çipleri F2'nin dosyasındadır, F1 yalnız yerini ayırır |

- **Yeni ikonlar** (Lucide, §1.4 listesine eklenir): `maximize-2` · `minimize-2` · `scissors` (pencere) · `hard-drive` (disk) · `shield-alert` (engel). Mevcutlardan: `download` (iniyor) · `hourglass` · `loader-2` · `check-circle-2` · `x-circle` · `alert-triangle` · `pause` · `play` · `power` · `image-off` · `refresh-cw` (Tekrar dene) · `volume-2` · `volume-off` · `folder-open` · `clapperboard`.
- `gezin("olay", tarih=, no=, sekme="kesit"|"genis"|"tepki"|"taslak")` — `sekme` yeni isteğe bağlı parametre; "hazır" bildirimi `sekme="taslak"` ile açar. `gezin("olaylar", kesit="iniyor_kuyrukta"|"basarisiz"|"hazir"|"kapali")` yeni isteğe bağlı filtre.
- Her yerde "Kesit" = `kesit.mp4` (−25 sn önce; bitiş = max(chat normale dönüş, tepki anı)+5 sn; toplam 20–45 sn; ayardan değişir), "Geniş" = `kesit_genis.mp4` (−60/+30 sn). Arayüz metinlerinde dosya adı değil bu iki ad geçer; dosya adı yalnız Dosyalar listesi ve ipuçlarında görünür.

### 16.1 Kesit durum çipi (`KesitCipi`)
Rozet ailesindendir ama **büyük harf değil** (sayı/saat içerdiği için okunur olsun): yükseklik 24, `r_rozet`, iç boşluk 0x10 (ikon 14 px + 6 px boşluk + yazı), yazı `t_kucuk` 12/600, `yazi`. `boyut="buyuk"` (Olay Detay) yükseklik 32, yazı `t_govde_k`, ikon 16. Metin değişince çip genişler, asla kesilmez (sayılar "%100", "99. sıra" dahil). Çipin altında/yanında **ikinci satır** (`t_kucuk`, `yazi2`, tek satır, `ElideRight` + tooltip) ayrıntıyı verir.

| Durum (`durum`) | İkon / renk | Çip metni | İkinci satır | Çip zemini / çerçeve | Tooltip |
|---|---|---|---|---|---|
| `yok` | `clapperboard` `kapali` | `Kesit yok` | "Elle ekleyebilirsin" | şeffaf / `cizgi` | "Bu olay için otomatik kesit planlanmadı." |
| `kuyrukta` | `hourglass` `bilgi` | `Kuyrukta · sıra 2` | "Sırası gelince başlar" (sıra 1: "Birazdan başlar"; internet yoksa "İnternet gelince başlar") | `bilgi_soluk` / yok | "Aynı anda tek kesit iner. Güç puanı yüksek olan önce alınır." |
| `iniyor` | `download` `bilgi` | `İniyor %42` | "3,2 MB/sn · ~20 sn kaldı" | `bilgi_soluk`; çipin altında 2 px ilerleme çizgisi (`bilgi`, uzunluk = yüzde) | "Kesit indiriliyor." |
| `isleniyor` | `loader-2` (dönen) `bilgi` | `İşleniyor` | aşama: "Doğrulanıyor…" / "Kapak çıkarılıyor…" / "Taslak hazırlanıyor…" | `bilgi_soluk` | "İndirme bitti, dosyalar hazırlanıyor." |
| `hazir` | `check-circle-2` `canli` | `Hazır` | "1080p60 · 38 MB" | `canli_soluk` | "Kesit hazır." |
| `hazir` + `alt_kalite` | `alert-triangle` `uyari` | `Hazır · 720p` | "Alt kalite kullanıldı" | `uyari_soluk` / `#FF9F4366` | "En yüksek kalite alınamadı, bir alt kalite kullanıldı. [Kesiti yeniden al] ile tekrar denenebilir." |
| `basarisiz` | `x-circle` `#FF7A90` | `Başarısız` | kısa neden (≤24 kr.): "Yayın kaydı yok" · "Bağlantı koptu" · "Dosya bozuk" · "Disk dolu" · "Kick engelledi" · "Beklenmeyen hata" | `#3A0F1C` / `#FF7A90`, yazı `#FFB3C0` | tam hata metni + "Tekrar dene ile yeniden alabilirsin." |
| `engel` | `shield-alert` `uyari` | `Engel · 28 dk` (kalan dk, dakikada bir güncellenir) | "14:20'de yeniden denenecek" | `uyari_soluk` / `#FF9F4366` | "Kick indirmeyi engelledi. Kibar kalmak için 30 dk bekleniyor." |
| `duraklatildi` | `pause` `uyari` | `Duraklatıldı` | "Otomatik kesit duraklatıldı" / "Sen duraklattın" | `uyari_soluk` / `#FF9F4366` | "Devam edilince sıradaki kesitler inmeye başlar." |
| `vod_bekleniyor` | `hourglass` `bilgi` | `VOD bekleniyor` | "Sonraki deneme 12:40" | `bilgi_soluk` | "Yayın henüz kaydedilmedi. Kayıt hazır olunca otomatik denenir." |
| `kapali` | `power` `kapali` | `Kapalı` | "{ad} için kapalı" / "Otomatik kesit kapalı" | şeffaf / `cizgi`, yazı `yazi2` | "Otomatik kesit bu yayıncı için kapalı. Yine de alabilirsin." |

- **Eylem düğmesi** (çipin sağında, yalnız ilgili durumda): `basarisiz` ve `vod_bekleniyor` → `refresh-cw` 28x28 hayalet ikon düğme, `accessibleName` "Tekrar dene", tooltip "Tekrar dene". `kapali` ve `yok` → `download` 28x28, tooltip "Kesiti şimdi al". `engel`/`duraklatildi`'da düğme YOK (zorlama engeli artırır); tooltip'te "Devam et" yolu üst çubuktan (§16.5). Büyük hâlde (kart/detay) metinli: **[Tekrar Dene]** ve **[Kesiti Al]** (36 px).
- `hazir` olunca çip 3 sn `canli_soluk` vurgusu (180 ms) yapar; `isleniyor → hazir` geçişinde sayfa 2 sn'lik yoklama beklemeden güncellenir (olay akışı `kesit_degisti`).
- Yüzde ve hız 1 sn'de bir güncellenir (liste yeniden çizilmez, yalnız çip).

### 16.2 Olaylar listesi (§6'ya ekler)

**Kapak küçük resmi (`KapakKucuk`).** Dikey 9:16 (kaynak `kapak.jpg` 1080x1920; Shorts'a uygun ve tepki anından alındığı için olayı bir bakışta ayırt ettirir). Liste için `kapak_kucuk.jpg` 144x256 (JPEG, backend üretir) HiDPI için kullanılır, ekranda şu boyutlarda çizilir; çerçeve 1 px `cizgi`, köşe `r_kucuk`, `Qt.KeepAspectRatioByExpanding` kırpma:

| Yer | Boyut | Satır yüksekliği |
|---|---|---|
| Tablo, S (1280) | 36x64 | 84 (64 ana + 20 ikincil satır) |
| Tablo, M | 36x64 | 64, ikincil satır yok |
| Tablo, L (1920) | 28x50 (satır 56, 3 px boşluk) | 56 |
| Kart görünümü | 72x128 | — |
| Hover tooltip (tüm yerler, 400 ms) | 144x256 büyük önizleme + altında "Kapak · tepki anı" `t_kucuk` | — |

Hover'da küçük resim üstünde `play` ikonu (20 px, `perde` zeminli daire); tıklama = Olay Detay (çift tık gerekmez), oynatma orada. **Yer tutucular** (aynı boyut, `yukseltilmis` zemin, ortada 16 px ikon, hiç boş kare görünmez): `kuyrukta` → `hourglass` `bilgi`; `iniyor`/`isleniyor` → `loader-2` dönen `bilgi`; `basarisiz` → `x-circle` `#FF7A90`; `engel`/`duraklatildi`/`vod_bekleniyor` → `hourglass` `uyari`/`bilgi`; `yok`/`kapali` → `image-off` `yazi3`; `hazir` ama dosya okunamıyorsa `image-off`. Kapak, kesit `isleniyor` aşamasında oluşur; hazır olunca 180 ms çapraz geçişle yerine gelir.

**Tablo (`OlayTablosu`).** Sütunlar (§6.3'e göre değişenler; sıra soldan sağa):

| Sütun | Genişlik | Kural |
|---|---|---|
| Seç (yeni) | 40 sabit | 20 px onay kutusu (`cizgi_guclu` çerçeve, seçili `marka_dugme` zemin + beyaz ✓); işaretsizken yalnız satır hover'ında veya herhangi bir satır seçiliyken görünür (yer hep ayrılır, kayma olmaz). Başlıkta "hepsi" onay kutusu (görünen filtreli satırlar) |
| No | 64 sabit | aynı |
| Kapak (yeni) | S/M 52, L 44 sabit | `KapakKucuk` ortalı |
| Yayıncı, Saat, Puan | aynı | |
| VOD, En çok yazılanlar | aynı | S'de ikincil satıra iner (§6.3) |
| **Kesit (yeni)** | **168 sabit** | 1. satır `KesitCipi` + (varsa) 28 px eylem düğmesi sağda; 2. satır çipin ikinci satırı. L'de (tek satır 56 px) ikinci satır çipin sağına inline sığmazsa tooltip'e taşınır, çip tek başına kalır |
| Dosyalar | 108 sabit | **4 ikon** (PDF, yorum, taslak, meta): kesit ikonu bu sütundan KALDIRILDI (Kesit sütunu gösterir) |
| Etiket, Eylem | aynı | |

S (1280, tablo genişliği 1000) toplamı: 40+64+52+140+88+80+168+150+120 = 902; Yayıncı esnek (140+98). **Hiç düşmeyecek öncelik listesi** (§6.3) eklenir: Seç, Kapak, Kesit. S'de VOD, En çok yazılanlar, Dosyalar ikincil satıra iner: `VOD 1:02:00 · oha ×142 ahaha ×60 · ✓PDF ✓yorum ✓taslak`. L (1920): tüm sütunlar tek satır, ek "Klip" (60) ve "Pencere mesajı" (96) sütunları §6.1'deki gibi.
Kesit sütunu başlığı `KESİT` (`t_mikro`); sıralama yok. Satırda `basarisiz` olunca satırın solunda 3 px `#FF7A90` şerit (seçili şeridi ezmez, ikisi yan yana).

**Filtre çubuğu.** 6. açılır **Kesit**: `Hepsi · Hazır · İniyor / Kuyrukta · Başarısız · Kapalı / Yok`; çip `Kesit: Başarısız ✕`. 1280'de çubuk 2 satıra sarar (arama + 3 açılır / Puan + Kesit + Sırala + görünüm), kesilme yok. Alt çubuktaki "8 kesit bekliyor" sayısı yeni model için **"2 kesit iniyor · 1 kuyrukta · 1 başarısız"** olur; her parça tıklanınca ilgili filtre uygulanır; hepsi sıfırsa bu bölüm gizlenir.

**Toplu seçim ve [Kesitleri Al].**
- Seçim: onay kutusu, Shift+tık aralık, Ctrl+tık ekleme, Ctrl+A hepsi; `Esc` seçimi kaldırır. Seçili satır `secili` zemin.
- En az 1 satır seçilince alt çubuk (§6.6, 40 px) **seçim çubuğuna** dönüşür (56 px, `yukseltilmis`, `golge_1`, 180 ms kayarak): 
```
| [x] 3 olay seçili      Kesiti olmayanları seç (5)         [Seçimi Kaldır] [Kesitleri Al (3)] |
```
  `Kesitleri Al (n)` birincil (40 px), `n` = kesiti alınabilir seçili olay sayısı (`yok`, `kapali`, `basarisiz`, `vod_bekleniyor`); `hazir`, `iniyor`, `kuyrukta` atlanır. Atlanan varsa düğme ipucu "2 olayın kesiti zaten hazır ya da sırada, atlanır." `n=0` ise düğme pasif, ipucu "Seçili olayların hepsinin kesiti hazır ya da sırada.". Basınca onay istenmez; toast "3 olay kuyruğa eklendi · önce güç puanı yüksek olan iner." Kapalı yayıncıların olayları da (elle istek yayıncı kapalıysa geçerli) kuyruğa girer. Motor duraklıysa toast "Kuyruğa eklendi. Otomatik kesit duraklatıldığı için başlamadı." + [Devam et].
- Seçim çubuğu §6.6 alt çubuğunun yerini alır, kapanınca eski alt çubuk geri gelir.
- Klavye: `D` = seçili olaylar için Kesitleri al.

**Kart görünümü (§6.5 yeniden çizim).** `OlayKarti` **320x296** (S 2, M 3, L 4 sütun, sütun eşit doldurur; en düşük genişlik 320). "Yorum önizleme şeridi" karttan kalktı (Olay Detay'da duruyor); yerini kapak aldı.
```
+----------------------------------------------+ 320 x 296, iç boşluk 16
| [x]+-------+  4,2x [flame]                    |  puan t_sayi_l sari, sağa hizalı
|    |       |  #006 . RRaenee                  |  mono + ad (…)
|    | kapak |  12:41:07 . VOD 1:02:00          |  t_kucuk yazi2
|    | 72x128|  [↓ İniyor %42]                  |  KesitCipi (24)  [refresh 28 varsa]
|    |       |  3,2 MB/sn . ~20 sn kaldı        |  ikinci satır
|    +-------+                                  |
| [oha x142] [ahaha x60] [+1]                   |  24 px, 3 çip
| ~~~~~~~~~ mini hız grafiği (±60 sn, 48) ~~~~~ |
| PDF  yorum  taslak  meta     [Gerçek]  [↗][▭][⋯]|  36 px alt satır, ikon eylemler
+----------------------------------------------+
```
Onay kutusu kapağın sol üst köşesinde (kapak içi, 4 px boşluk); hover/seçimde görünür. `basarisiz` kartta çip yanında **[Tekrar Dene]** metinli 32 px düğme alt satıra eklenmez; çip satırındaki 28 px ikon düğme kullanılır (tooltip). Tüm kart tıklaması = Olay Detay; kapak tıklaması = Olay Detay (`sekme="kesit"`).

**Durumlar (ek).**
| Durum | Görünüm |
|---|---|
| Motor kapalı (Ayarlar'dan) | tüm satırlarda çip `Kesit yok` (kapalı yayıncıda `Kapalı`); listede üstte tek satır bilgi şeridi (`bilgi_soluk`): "Otomatik kesit kapalı. Olaylar yine kaydediliyor; kesiti elle ekleyebilir ya da [Ayarlar'dan aç]." |
| Motor duraklı | çipler `Duraklatıldı`; üstte `uyari_soluk` şerit "Otomatik kesit duraklatıldı. [Devam et]" (ayrıca üst bant §16.5) |
| İnternet yok | `kuyrukta` çipi "İnternet gelince başlar"; iniyor olanlar `kuyrukta`'ya döner |
| Kapak yüklenirken | `Iskelet(36,64)` |
| Liste yükleniyor / hata | §6.7 aynen |

### 16.3 Olay Detay (§7'ye ekler)

**16.3.1 Başlık.** §7.2 başlığına `KesitCipi(buyuk)` eklenir (VOD'dan sonra, etikete önce). **[Kesit ekle]** düğmesi otomatik açıkken her zaman ikincil ve metni **"Elle kesit ekle"**, kesit varken **"Kesiti değiştir"**; kesit alınamadıysa (`basarisiz`/`kapali`/`yok`) birincil kırmızı "Kesiti Al" ile yer değiştirir (elle ekle onun yanında ikincil kalır). Yayıncı Detay "Bu yayıncının anları" kompakt satırlarında kapak YOK, yalnız çip.

**16.3.2 Yerleşim.**

1280x800 (S; içerik 1048, kenar 24, kullanılabilir 1000; sol 576, sağ 408, boşluk 16):
```
| ‹ #006 RRaenee 12:41:07 [4,2x] VOD 1:02:00 [Hazır] [Gerçek ✓ v]                    |
| [Kick'te aç] [Klasörü aç] [Kesiti değiştir]              [Gerçek] [Sahte…]  [⋯]   |
|-----------------------------------------------------------------------------------|
| SOL 576                                        | SAĞ 408                          |
| +-- Oynatıcı (kart, yük. ~440) -------------+ | +-- Kesit (durum kartı, ~200) --+ |
| | [Kesit][Geniş][Tepki][Taslak]   (36)      | | | [Hazır]  Kaynak: Canlı (DVR)  | |
| | +--------------------------------------+ | | | 1080p60 · 38 MB · 35 sn      | |
| | |        video 544x306 (16:9)          | | | | Deneme 1                      | |
| | +--------------------------------------+ | | | [Kesiti yeniden al] [Pencere…]| |
| | [▶] 0:12 / 0:35 ===|====o===== [vol][⛶]  | | +-------------------------------+ |
| +-------------------------------------------+ | +-- Dosyalar (11 satır x 44) ----+ |
| +-- Olay çevresi hız (±60 sn) ---------------+ | | ...                           | |
| +-- En çok yazılanlar ------------------------+ | +-- İzleyici klipleri ---------+ |
| +-- Yorum görselleri -------------------------+ | | 4 satır x 64 + başlık         | |
| +-- Chat (olay ±60 sn), tam genişlik, 420 -----------------------------------------+ |
```
**GÜNCEL (S/M): yukarıdaki çizim eskidir.** Oynatıcı kartı + Kesit durum kartı SOLDA (576), Chat SAĞDA (408) yan yana; hız grafiği, en çok yazılanlar, yorumlar, dosyalar, izleyici klipleri altta (§7.1 "Güncel yerleşim"). L aşağıdaki gibi kalır.

1920x1080 (L; içerik 1688, kenar 32, kullanılabilir 1624; 2 satır, 3'er sütun):
```
| SATIR 1:  Oynatıcı kartı 700 (video 668x376) | Kesit durumu + Dosyalar 440 | İzleyici klipleri 452 |
| SATIR 2:  Hız grafiği + En çok yazılanlar 520 | Chat (olay ±60 sn) 600      | Yorum görselleri 472  |
```
(boşluk 16; 700+440+452+32 = 1624; 520+600+472+32 = 1624). §7.1'de sağ sütunda duran Dosyalar satır 1'e çıktı. Satır 1 yüksekliği ~540 (oynatıcı kartı belirler; diğer iki sütun kendi içinde kaydırılır), satır 2 kalan yüksekliği doldurur.

**16.3.3 Oynatıcı (`Oynatici`, QtMultimedia).**
- `QMediaPlayer` + `QAudioOutput` + `QVideoWidget` (kart içinde sabit yükseklikli video kutusu). Video kutusu boyutu **sekmeden bağımsız sabittir** (S 544x306, L 668x376; sekme değişince sayfa zıplamaz). Zemin `zemin` `#0B0E11`, köşe `r_kucuk`.
- **9:16 (Taslak) yerleşimi:** video, kutuya orantılı sığdırılır (letterbox): S'de 172x306, L'de 212x376, yatayda ortalı, sol-sağ boşluk kutu zemini (`zemin`). 16:9 kaynaklar kutuyu doldurur. Kutu sağ üstte 12 px boy etiketi çipi (`t_mikro`, `perde` zemin): `16:9` / `9:16`. Taslakta kullanıcı büyütmek isterse **Tam ekran** (aşağıda) dikeyi ekran yüksekliğine sığdırır.
- **Sekmeler (`SegmentSecici`, kart başlığında, 36 px, §1.6 sekme stili, seçili `sari` alt çizgi):** `Kesit · Geniş · Tepki · Taslak`. Varsayılan: gelen `sekme` yoksa `Kesit`; o yoksa ilk kullanılabilir. Dosyası olmayan sekme pasif (%40) ve ipucunda nedeni:
  - Kesit: "Kesit henüz inmedi." (iniyorsa "Kesit iniyor: %42.")
  - Geniş: "Geniş kesit yok."
  - Tepki: "Tepki anı, kesit inince bulunur."
  - Taslak: "Taslak, kesit inince hazırlanır." (hata: "Taslak üretilemedi.")
  Klavye `1`-`4` sekmeyi seçer (metin kutusunda yazarken çalışmaz). Sekme değişince oynatma durur, başa sarılır, otomatik oynatma YOK.
- **Kontrol çubuğu (`OynaticiKontrol`, 48 px, video altında):** `[play/pause 36]` · süre `0:12 / 0:35` (`t_mono`, tabular, genişlik `99:59 / 99:59` ölçüsünden) · **zaman çubuğu** (esnek) · `[volume-2/volume-off 36]` + ses kaydırıcısı (S 72, L 96 px) · `[maximize-2 36]` (Tam ekran). Hız seçimi, döngü, altyazı yok (gereksiz).
- **Zaman çubuğu:** ray 6 px (üzerine gelince 10), `cizgi_guclu`; oynayan kısım `sari`; tutamaç 12 px `sari` daire (hover/sürüklemede). Tıklama/sürükleme sarar; önizleme etiketi fare altında `0:19` (§1.7 tooltip stili). **İşaretler** rayın üstünde, ray dışında 14 px yüksek:
  - **Olay anı:** 2 px `marka` dikey çizgi, tepesinde 8 px `marka` üçgen; üzerine gelince "Olay anı 0:25". Kesit'te 25. sn (önce_sn), Geniş'te 45. sn, Tepki'de gösterilmez (1-2 sn'lik dosya), Taslak'ta `taslak_parcalar` verisindeki konumda.
  - **Tepki anı:** 8 px `yazi` (beyaz) elmas + `zap` ikonu yok (yalnız elmas); "Tepki anı 0:27". Tepki sekmesinde yok.
  - **Taslak**: ray 3 bölüme ayrılır (arası 2 px): `Tepki` (`bilgi_soluk`), `Olay` (ray rengi), `Tepki + yorumlar` (`marka_soluk`); bölüm adı hover'da tooltip.
  - İşaretler tıklanabilir: tıklayınca o ana atlar (olay anı: 3 sn öncesinden başlar, "gerçekten tepki verdi mi" kontrolü kolay olsun).
- **Tam ekran:** `F` / çift tık / düğme; kontrol çubuğu 2 sn sonra gizlenir (fareyle gelir), `Esc` ya da `F` çıkar; ses/başlık korunur. Pencere tam ekrana geçmez, yalnız video (`QVideoWidget.setFullScreen`).
- **Klavye (oynatıcıya odak varken ya da sayfa):** `Boşluk` oynat/duraklat · `←`/`→` 5 sn geri/ileri · `↑`/`↓` ses · `M` sessiz · `F` tam ekran · `1-4` sekme.
- **Durumlar (video kutusu içinde):**
| Durum | Görünüm |
|---|---|
| Yükleniyor | `Iskelet` + ortada `loader-2`; ilk kare gelince kalkar. İlk kare gösterilir (duraklı), kapak kullanılmaz |
| Kesit kuyrukta / iniyor / işleniyor | kutu ortasında 48 px soluk `clapperboard`, `t_baslik2` "Kesit sırada bekliyor (2. sıra)." / "Kesit iniyor… %42" + 6 px ilerleme çubuğu (`bilgi`) / "Kesit hazırlanıyor…"; hazır olunca kendiliğinden yüklenir, oynatmaz |
| Başarısız | `HataPaneli` kutu içinde: "Kesit alınamadı: {neden}." [Tekrar Dene] [Elle Kesit Ekle] |
| Engel / duraklı | "Otomatik kesit duraklatıldı." (ya da "Kick engelledi, 14:20'de yeniden denenecek.") [Devam Et] (yalnız duraklıda) |
| Kapalı / yok | "Bu olay için kesit alınmadı." [Kesiti Al] [Elle Kesit Ekle] |
| Oynatılamıyor (kodek/QtMultimedia hatası) | "Bu video uygulamada oynatılamadı." [Varsayılan Oynatıcıda Aç] (`xdg-open`) |
| Dosya silinmiş (dosya yok) | "Bu dosya bulunamadı. [Yeniden al]" |
| Çevrimdışı internet | oynatıcı etkilenmez (yerel dosya) |
| Canlı | n/a; olay sürerken kesit "iniyor" olabilir |
- Sayfadan çıkınca oynatıcı durdurulur ve kaynak bırakılır (`setSource(QUrl())`); kesit yeniden alınırken dosya kilidi olmasın diye de bırakılır. Ses düzeyi/sessiz uygulama durumunda (QSettings, Ayarlar'da DEĞİL) kalıcı; varsayılan %60.
- İzleyici klibi oynatılırken (§16.3.6) sekmeler seçimsiz kalır, kutunun üstünde şerit: "Oynatılıyor: izleyici_01.mp4 · paylaşan ali_54" + [Kesite Dön] (hayalet).

**16.3.4 Kesit durum kartı (`KesitDurumKarti`).** Kart başlığı `KESİT` (`t_mikro`); S'de ~200 px, L'de ~190 px. Satırlar (hepsi `t_govde`, etiket `t_kucuk yazi2`):
```
+-- KESİT -----------------------------------------------+
| [✓ Hazır]                       Kaynak  Canlı yayın (DVR) |
| Kalite  1080p60 · 38 MB · 35 sn          Deneme  1        |
| [!] Alt kalite kullanıldı (720p30). En yüksek kalite 2    |
|     denemede alınamadı.                                    |
| [x] Hata: Yayın kaydı bulunamadı.            [Ayrıntı]    |
| Sonraki deneme 12:40                                       |
| [Kesiti yeniden al]  [Pencereyi değiştirip al…]            |
+----------------------------------------------------------+
```
- Üst satır: `KesitCipi(buyuk)` solda (ikinci satırı olmadan; ikinci satır aşağıda "Kalite" satırı olur), sağda **Kaynak**: `Canlı yayın (DVR)` / `Yayın kaydı (VOD)` / `Elle eklendi`.
- Satır 2: **Kalite** `1080p60`, boyut, süre (`bicim.sure`) · **Deneme** `1` (kaçıncı deneme; "Deneme 3" 2 başarısızlıktan sonra alt kaliteyi hatırlatır).
- **Alt kalite uyarısı** (yalnız `alt_kalite`): `uyari_soluk` satır, `alert-triangle` `uyari`, metin "Alt kalite kullanıldı ({kalite}). En yüksek kalite 2 denemede alınamadı." — en çok 3 satır, "…" + tooltip.
- **Hata satırı** (yalnız `basarisiz`): bordo mini `HataPaneli` (`#3A0F1C`, çerçeve `#FF7A90`, ✕), tam `hata` metni 2 satırda sarar; [Ayrıntı] son 20 log satırı. `sonraki_deneme` varsa altında "Sonraki deneme 12:40" (`bilgi` ikonu `hourglass`).
- **[Kesiti yeniden al]** (ikincil, `refresh-cw`, 36): `hazir` ise önce `Onay`: "Mevcut kesit ve geniş kesit yedeklenip yenileri indirilsin mi?" [Vazgeç] [Yeniden Al]; yedek olay klasöründe `onceki/` altına gider (geri alma için). `basarisiz`/`vod_bekleniyor`/`kapali`/`yok` ise onaysız çalışır ve metni "Kesiti al" olur. İşlem anında çip `kuyrukta`'ya geçer, düğme `yukleniyor`. Motor `engel`/`duraklatildi` ise düğme pasif, ipucu "Kick engelledi. {dk} dk sonra denenebilir." / "Otomatik kesit duraklatıldı. Önce Devam et."; saatlik sınır dolmuşsa "Bu saatlik indirme sınırı doldu ({n}/{sınır}). {saat}'te açılır."
- **[Pencereyi değiştirip al…]** (ikincil, `scissors`, 36): diyalog aşağıda. İki düğme yan yana sığmazsa alt alta (S'de kart içi 376 px → iki düğme ~170+210 sığar; sığmazsa satır sarar, kesilmez).

**16.3.5 "Pencereyi değiştirip al" diyaloğu (`PencereDiyalogu`, 480 px, `r_diyalog`, `perde` arka).**
```
+-- Kesit penceresini değiştir ---------------------------+
| Olay anına göre kaç saniye alınsın? Kayıt: 12:41:07      |
|                                                           |
| [x] Kesit   (kesit.mp4)                                   |
|     Önce  [ 25 ] sn   Bitiş payı [ 5 ] sn   Toplam 20-45 sn |
| [x] Geniş   (kesit_genis.mp4)                             |
|     Önce  [ 60 ] sn     Sonra  [ 30 ] sn     Toplam 90 sn |
|                                                           |
| Alınacak aralık: VOD 1:01:35 – 1:02:10                    |
| [ ] Bu pencereleri ayarlara da kaydet                     |
|                                      [Vazgeç] [Kesitleri Al]|
+----------------------------------------------------------+
```
- Her dosya için onay kutusu (en az biri seçili). Sayı kutuları 72 px, ▲▼ ile 5'er sn; **Önce** 5–180, **Sonra** 5–120. Başlangıç değerleri o olay için kullanılanlar (yoksa Ayarlar). "Alınacak aralık" `t_mono`, kutular değişince canlı güncellenir (Kesit için; geniş aralığı tooltip'te).
- Doğrulama (çerçeve `#FF7A90` + ✕ + 12 px metin): "Önce 5 ile 180 arasında olmalı." · "Sonra 5 ile 120 arasında olmalı." · "Geniş kesit, kesitten kısa olamaz."
- Sonuç: **[Kesitleri Al]** birincil; mevcut dosya varsa üstte uyarı satırı "Mevcut dosyalar yedeklenecek." Basınca diyalog kapanır, çip `kuyrukta`, toast "#006 kuyruğa eklendi." Onay kutusu işaretliyse ayar da güncellenir ("Yeni pencereler sonraki olaylardan itibaren geçerli.").
- Canlı yayında "sonra" kısmı henüz oluşmamışsa motor bekler; diyalogda not: "Yayın sürüyorsa 'sonra' kısmı dolana kadar beklenir." (`t_kucuk`, `bilgi` ikonu).

**16.3.6 İzleyici klipleri (`KlipListesi`).** Kart başlığı `İZLEYİCİ KLİPLERİ` + `Rozet("Klip 4", sari)`; kart içi 16, satırlar 64 px, çizgi 1 px `cizgi` ile ayrılır; ilk 4 satır görünür, fazlası "Tümünü göster (7)" (kartı genişletir).
```
| +--------+  ali_54 paylaştı                       [▶] [⋯]|
| | 80x45  |  12:41:42 · 0:30 · 1080p · 12 MB               |
| |  0:30  |  [Hazır]                                       |
| +--------+                                                 |
```
- Küçük resim 80x45 (16:9, `r_kucuk`), sağ altında süre çipi (`perde` zemin, `t_mikro` mono "0:30"). Yok → `film` ikonu.
- Metin: satır 1 paylaşan nick (kendi `nickrenk`, 600, `…`), "paylaştı"; satır 2 paylaşım saati (mono) · süre · çözünürlük · boyut; satır 3 küçük `KesitCipi` (24 px; yalnız durumlar: `Kuyrukta`, `İniyor %60`, `Hazır`, `Başarısız · Klip açılamadı` (Kick'ten silinmiş/özel olabilir), `Kapalı`).
- Eylemler (36 px ikon düğme): **[▶] Oynatıcıda aç** (ipucu; `Hazır` ise yukarıdaki oynatıcı kutusunda çalar ve sayfa oynatıcıya kayar), **[⋯]**: `Klasörü aç`, `Tekrar dene` (başarısızsa), `Kick'te aç` (link). Metinli düğme yok.
- Sıralama: paylaşım saatine göre (eski → yeni). Hover `hover`, satır tıklaması = oynatıcıda aç.
- Durumlar: **boş** "Bu olayda chat'te klip paylaşılmadı." (`BosDurum` küçük, ikon `film`, tek satır) · **indirme kapalı** "İzleyici klipleri indirilmiyor. [Ayarlar'dan aç]" · **yükleniyor** 2 iskelet satır · **hata** "Klip listesi okunamadı. [Tekrar dene]".

**16.3.7 Dosya kontrol listesi (§7.4'e ekler).** Satır sırası: `chat_tam.pdf` · `en_cok_yazilanlar.pdf` · `yorumlar/` · `meta.json` · `kesit.mp4` · **`kesit_genis.mp4`** · **`kapak.jpg`** · `tepki.mp4` · Sesler · `taslak.mp4` · **`klipler/`**. İlerleme çubuğu "6/10 hazır" (klipler sayılmaz, isteğe bağlı). Yeni satırlar:

| Satır | hazır | beklemede / diğer |
|---|---|---|
| `kesit_genis.mp4` | "Hazır · 70 MB · 65 sn" [Aç] | kesit ile aynı durum çipleri (`iniyor %42`, `kuyrukta`…); `hata`: "Üretilemedi: {neden}" [Tekrar üret] |
| `kapak.jpg` | küçük resim 22x40 + "Hazır · 180 KB" [Aç] | "Kesit inince hazırlanır" |
| `klipler/` | "{n} klip · 24 MB" (tıklayınca klasör) | n=0: "Klip paylaşılmadı" (gri `check`); kapalı: "İzleyici klipleri kapalı" (`power` gri) |

`kesit.mp4` satırı: artık "bekleniyor" metni **"Kesit otomatik iniyor."** (kuyrukta/iniyor/işleniyor için çip + yüzde satır içinde); yalnız `basarisiz`/`kapali`/`yok`'ta §7.4'ün **kesit ekleme alanı** (sürükle-bırak, 96 px) açık görünür; otomatik süreçte alan kapalı, satırda "[Elle ekle]" bağlantısı alanı açar. "Kesit bekleniyor. Kick'te klip al…" cümlesi yalnız motor **kapalıyken** kullanılır (§8 yedek akışı aynen).

**16.3.8 Olay Detay durumları (ek).** Kesit kartı ve oynatıcı §16.1'deki her durumu gösterir; sayfa 2 sn'de bir yoklar, `kesit_degisti` olay akışı varsa anında günceller. Yükleniyor: kart iskeleti + oynatıcı iskeleti. Olay klasörü yoksa §7.5 aynen.

### 16.4 Ana Ekran: İndirme kuyruğu kartı (`KuyrukKarti`, F1)
**Yer:** Genel durum şeridinin (§4.1.1) hemen altında, Yayıncılar başlığının üstünde, **tam içerik genişliği**, **sabit yükseklik 120** (idle/dolu fark etmez, sayfa zıplamaz). Şerit ile kart arası 16. 1280x800'de şerit + kuyruk kartı + kartların ilk satırı ilk görünümde sığar (96+16+120+16+32 başlık = 280, ilk kart satırının ~440 px'i görünür); 1920'de 4 kart tek satırda yine görünür. Tüm kart tıklaması = `gezin("olaylar", kesit="iniyor_kuyrukta")`; "şu an inen" bölümü tıklaması = o olayın detayı.
```
+-- İNDİRME KUYRUĞU ------------------------------------------------------------------+ 120
| ŞU AN İNEN                       | SIRADA (2)                  | BUGÜN        [Çalışıyor] |
| #006 RRaenee · 4,2x    İniyor %42| 2. sıra  #007 Elraenn  5,0x | 7 kesit indi              |
| [=======o=========.........]     | 3. sıra  #008 PintiPanda 3,1x| 412 MB · 1 başarısız      |
| 3,2 MB/sn · ~20 sn kaldı         | +1 daha                     | Bu saat 6/20               |
+---------------------------------------------------------------------------------------+
```
- 3 hücre, 1 px dikey `cizgi` ayırıcı, iç boşluk 16 (§2.4 `S`: 40% / 32% / 28%; `L`: 34% / 34% / 32%, en çok 1800 px içerik). Üst etiketler `t_mikro` `yazi3`.
- **Şu an inen:** satır 1 `#006` (mono) + yayıncı (`…`) + puan (`sari`, "4,2x") solda; sağda `KesitCipi` yerine yalnız yüzde `t_sayi_l` değil **`İniyor %42` çipi**; satır 2 ilerleme çubuğu 6 px (`cizgi` ray, `bilgi` dolgu, `r_rozet`); satır 3 `t_kucuk`: "3,2 MB/sn · ~20 sn kaldı" (sayılar tabular). Aşama `isleniyor` ise çubuk `loader-2` + "İşleniyor — Taslak hazırlanıyor…". Yoksa: "Şu an inen kesit yok" `t_govde_k` + `yazi2` "Yeni olay yakalanınca otomatik başlar."
- **Sırada:** en çok 3 satır (24 px): sıra no (mono) · `#007` · yayıncı (`…`) · puan (`sari`). 3'ten çoksa son satır "+4 daha". Boş: "Sırada kesit yok." Sıra, güç puanına göre.
- **Bugün:** `t_sayi_l` "7" + "kesit indi"; altı "412 MB · 1 başarısız" (başarısız 0 ise yazılmaz) ve "Bu saat 6/20 indirme" (`yazi2`; sınır dolunca turuncu). Sağ üstte motor `Rozet` (`canli` Çalışıyor / `bilgi` İniyor / `sessiz` Duraklatıldı / `cevrimdisi` Kapalı / `hata`).
- **Motor durumları (kart içinde):**

| Motor | Şu an inen hücresi | Not |
|---|---|---|
| Çalışıyor, boş | "Şu an inen kesit yok" | |
| İniyor | yukarıdaki | |
| Engel (30 dk) | `shield-alert` turuncu "Kick engelledi — 28 dk bekleniyor" + "14:20'de yeniden denenecek" | kart çerçevesi `#FF9F4366` |
| Duraklatıldı | `pause` turuncu "Otomatik kesit duraklatıldı" + [Devam Et] (birincil 36, kart içinde) | |
| Kapalı (Ayarlar) | "Otomatik kesit kapalı" + [Ayarlar'dan aç] (ikincil) | kart %70 |
| İnternet yok | "İnternet yok — gelince devam edecek" | |
| Yükleniyor | `Iskelet` 3 hücre | |
| Hata (motor çöktü) | bordo mini panel "Kesit motoru çalışmıyor: {neden}" [Tekrar Dene] | |

### 16.5 Üst çubuk çipi ve uyarı bandı

**Çip (`MotorCipi`) — §2.3 tablosuna ekleme.** Sıra: Dinleyici · Tünel · **Kesit** · Kick · Mesaj bugün · Kayıp · Zil. 32 px yükseklik, çip kuralları aynı.

| Motor durumu | Çip metni | Nokta / ikon |
|---|---|---|
| `calisiyor` (boşta) | `Kesit · Çalışıyor` | yeşil nokta |
| `iniyor` | `Kesit · İniyor %42` | `download` mavi |
| `bekliyor_engel` | `Kesit · Engel · 28 dk` | `shield-alert` turuncu |
| `duraklatildi` | `Kesit · Duraklatıldı: engel` (kullanıcı duraklattıysa `Duraklatıldı`) | `pause` turuncu |
| `kapali` | `Kesit · Kapalı` | gri nokta |
| `hata` | `Kesit · Hata` | `x-circle` bordo |
Dar durumda (§2.3): `Kesit` + ikon/nokta, değer tooltip'te ("Kesit · İniyor %42").

**Açılır panel (360 px, `yukseltilmis`, `golge_1`).** Üstte durum cümlesi (`t_govde`), altında kısa liste, altta eylem:
- Çalışıyor: "Otomatik kesit çalışıyor. Yeni olaylar kendiliğinden iner." · "Bu saat 6/20 indirme · Bugün 7 kesit" · [Duraklat] (ikincil; ipucu "Şu an inen biter, yenisi başlamaz.").
- İniyor: "#006 RRaenee iniyor: %42 · 3,2 MB/sn" + sırada 2 satır · [Duraklat] · [Olay detayı] (hayalet).
- Engel: "Kick indirmeyi engelledi. Kibar kalmak için 30 dk bekleniyor (14:20'ye kadar). Sonra kendiliğinden denenir." · [Şimdi Dene] YOK (zorlama engeli artırır) yalnız bilgi.
- Duraklatıldı (engel): "Kick 3 kez art arda engelledi, otomatik kesit duraklatıldı. Chat dinleme etkilenmedi. Engel sürüyorsa tekrar engellenebilirsin; biraz bekleyebilirsin." · **[Devam Et]** (birincil, 40) · [Ayrıntı] (son 20 log satırı).
- Duraklatıldı (kullanıcı): "Otomatik kesit duraklatıldı. Kuyrukta 2 kesit bekliyor." · [Devam Et].
- Kapalı: "Otomatik kesit kapalı. Olaylar kaydedilir; kesiti elle ekleyebilirsin." · [Ayarlar'dan Aç].
- Hata: "Kesit motoru çalışmıyor: {neden}." · [Tekrar Dene] · [Ayrıntı].

**Uyarı bandı — Bant E (§3.3'e ek, kapatılamaz; öncelik en sonda: tünel > webhook > bağlantı > sessiz yayıncı > Bant E).** Çünkü chat'i etkilemez; ama çözülene dek kalır. Turuncu varyant (Bant B gibi: zemin `uyari_soluk` koyu üstünde, çerçeve `uyari`, 4 px `uyari` şerit, simge `pause`/`alert-triangle`):
```
| (!) Otomatik kesit duraklatıldı — Kick 3 kez engelledi. Chat dinleme etkilenmedi.                 |
|     Kuyrukta 2 kesit bekliyor.                                  [Ayrıntı]            [Devam Et] |
```
- Metin (tam): "Otomatik kesit duraklatıldı — Kick 3 kez engelledi." ikinci satır: "Chat dinleme etkilenmedi. Kuyrukta {n} kesit bekliyor."
- **[Devam Et]** (birincil kırmızı, 36): motor çalışır, ilk deneme 10 sn sonra; tekrar engellenirse bant geri gelir ve 30 dk bekleme yeniden başlar. Basınca bant "Düzeldi ✓ Otomatik kesit devam ediyor." (yeşil, 5 sn).
- Varyant — disk: "Diskte yer azaldı ({boş} kaldı) — otomatik kesit duraklatıldı." [Ayarlar'da gör] [Devam Et] (boş alan 2 GB üstüne çıkınca ya da elle devam ile kalkar).
- Varyant — araç yok: "Kesit aracı bulunamadı ({neden}). Otomatik kesit çalışmıyor." [Ayrıntı].
- Engel 30 dk beklemesi için bant AÇILMAZ (yalnız çip, toast, satır çipi).
- Bant, Ana Ekran kuyruk kartı, Olaylar şeridi ve Olay Detay aynı durumu gösterir; hepsi tek kaynaktan (`motor_durumu`).

### 16.6 Ayarlar → Kesit (§9'a ekler)
Ayarlar alt menüsüne **`Kesit`** eklenir, **`Tespit`'ten sonra** (menü: `Yayıncılar · Tespit · Kesit · Görseller · Bildirimler · İndirme klasörleri · Başlangıç · Ağ · Webhook / Tünel`; 9 bölüm, §9'daki "8 bölüm" 9 olur). Kaydetme çubuğu, Ctrl+S, `sari` değişim noktası, 960 px kart sınırı §9 gibi. Başlık `KESİT`.
```
| KESİT                                                                  |
| Otomatik kesit                                         [ Açık  (o) ]    |
| Olay yakalanınca video kesiti kendiliğinden indirilir.                  |
| ---------------------------------------------------------------------- |
| Hangi yayıncılar için                                                   |
|  (E) Elraenn                                           [ Açık  (o) ]    |
|  (R) RRaenee                                           [ Açık  (o) ]    |
|  (P) PintiPanda                                        [ Kapalı (o) ]   |
| ---------------------------------------------------------------------- |
| Kesit penceresi     Önce [25] sn   Bitiş payı [5] sn  Süre 20-45 sn [↺] |
| Geniş kesit         Önce [60] sn   Sonra [30] sn      Toplam 90 sn  [↺] |
| Kalite              [ En yüksek | 1080p | 720p ]                        |
| Saatlik sınır       [ 20 ] indirme / saat                          [↺] |
| İndirme hızı        [ Sınırsız | Sınırlı ]  [ 800 ] KB/sn                 |
| İzleyici klipleri   Chat'te paylaşılan klipleri de indir [ Açık (o) ]   |
| ---------------------------------------------------------------------- |
| DİSK                                                                    |
| Kesitler 3,8 GB · Geniş kesitler 2,1 GB · Klipler 0,4 GB · Boş 148 GB   |
| [██████████▒▒▒▒░░░░░░░░░░░░░░░░░░░░░]                                  |
| [🗑 30 günden eski geniş kesitleri sil]  (14 dosya · 2,1 GB)             |
```
Ayarlar (her biri `AyarSatiri`: ad `t_govde_k`, açıklama `t_kucuk`, kontrol sağda; 1920'de de kart 960 px):

| Ayar | Anahtar | Kontrol | Varsayılan | Aralık / kural | Açıklama metni |
|---|---|---|---|---|---|
| Otomatik kesit | `kesit.acik` | `Anahtar` | **Açık** | — | "Olay yakalanınca video kesiti kendiliğinden indirilir. Kapatırsan kesiti elle eklersin." Kapatınca aşağıdaki satırlar %40 pasif (disk bölümü hariç) |
| Yayıncılar | `kesit.yayincilar` | her yayıncıya `Anahtar` (avatar + ad, 48 px satır) | hepsi **Açık** | en az bir açık yoksa uyarı "Hiçbir yayıncı açık değil; kesit alınmayacak." | "Kapattığın yayıncının olaylarında kesit alınmaz. Olaylar yine kaydedilir; kesiti istersen elle alabilirsin." |
| Kesit penceresi | `kesit_once_sn`, `kesit_bitis_pay_sn`, `kesit_min_sn`, `kesit_max_sn` | dört sayı kutusu (72 px), birim "sn" | 25 / 5 / 20 / 45 | önce 5–180, pay 0–30, en az 5–120, en çok ≥ en az | "Olaydan 25 sn önce başlar. Bitiş: chat normale dönene ya da yayıncının sesi en yüksek olana kadar + 5 sn; süre 20 ile 45 sn arasında kalır." |
| Geniş kesit penceresi | `genis_once_sn`, `genis_sonra_sn` | aynı | 60 / 30 | geniş ≥ kesit (hata "Geniş kesit, kesitten kısa olamaz.") | "Montajda esneklik için kesitten daha uzun bir kopya." |
| Kalite | `kesit.kalite` | segment 3'lü | **En yüksek** | `En yüksek` · `1080p` · `720p` | "En yüksek: kaynağın en iyi kalitesi (genelde 1080p60). Düşük seçersen dosya küçülür, kalite düşer." Altında `t_kucuk`: "En yüksek alınamazsa 2 denemeden sonra bir alt kalite kullanılır; olay detayında belirtilir." |
| Saatlik sınır | `kesit.saatlik_sinir` | sayı kutusu (72 px) + "indirme / saat" | **20** | 1–60; >30 ise turuncu not "Yüksek sınır, Kick'in seni engelleme riskini artırır." | "Kick'i yormamak için saatte en çok bu kadar indirme yapılır." |
| İndirme hızı | `kesit.hiz_siniri_kbps` | segment `Sınırsız` · `Sınırlı`; Sınırlı ise sayı kutusu "KB/sn" | **Sınırsız** (0) | 100–5000 | "İnternetin yavaşsa, chat'i ve diğer işlerini yormaması için hızı sınırlayabilirsin." |
| İzleyici klipleri | `kesit.izleyici_klipleri` | `Anahtar` | **Açık** | — | "Chat'te paylaşılan Kick klipleri de olay klasörüne (klipler/) indirilir." |

- Her ayarın solunda `rotate-ccw` "Varsayılana dön". Değişiklik kaydı: "Yeni kesit ayarları bir sonraki olaydan itibaren geçerli." (kuyruktaki işlere uygulanmaz).
- **Disk satırı:** `hard-drive` ikonu; `t_govde` özet "Kesitler 3,8 GB · Geniş kesitler 2,1 GB · Klipler 0,4 GB · Boş alan 148 GB"; altında 8 px yığılı çubuk: kesit `sari`, geniş `bilgi`, klip `yazi2`, diğer çıktı `cizgi_guclu`, kalan ray `cizgi` (tooltip her dilim). Boş alan < 5 GB ise satır `uyari` turuncu ⚠ "Diskte yer azalıyor."; < 2 GB ise bordo ve motor duraklar (§16.5 disk bandı).
- **[Eski Geniş Kesitleri Sil]**: `tehlike` düğmesi (`trash-2`), tam etiket "30 günden eski geniş kesitleri sil"; yanında `t_kucuk` "(14 dosya · 2,1 GB)". Hiç eski dosya yoksa pasif, ipucu "30 günden eski geniş kesit yok." `Onay` (tehlikeli): başlık "Eski geniş kesitler silinsin mi?", metin "30 günden eski 14 geniş kesit silinecek (2,1 GB yer açılır). Kesitler, raporlar ve diğer dosyalar silinmez. Bu işlem geri alınamaz.", [Vazgeç] [Sil]. Sonra toast "14 dosya silindi · 2,1 GB yer açıldı." Silme sırasında düğme `yukleniyor`.
- Yükleniyor: ayar satırları iskelet · Hata: "Kesit ayarları okunamadı. [Tekrar dene]".

### 16.7 Bildirimler ve zil (§10'a ekler)
Toast ve zil kaydı türleri (zil kaydında aynı metin + `12 dk önce`):

| Olay | Tür / renk | Başlık | Metin | Eylem |
|---|---|---|---|---|
| Kesit hazır (taslak dahil) | başarı (`canli` şerit), `check-circle-2` | `#006 hazır — taslak hazır` | "RRaenee · 4,2x · 1080p60 · 38 MB" | gövde tıklaması = `gezin("olay", tarih, no, sekme="taslak")`; [Aç] |
| Kesit hazır (taslak üretilemedi) | başarı | `#006 hazır — kesit hazır` | "Taslak üretilemedi, kesit kullanılabilir." | gövde → `sekme="kesit"` |
| Alt kalite ile hazır | uyarı (`uyari` şerit) | `#006 hazır — alt kalite (720p)` | "En yüksek kalite alınamadı." | gövde → detay; [Yeniden al] |
| Birden çok hazır (20 sn içinde ≥3) | başarı | `3 kesit hazır` | "#006, #007, #008" | gövde → `gezin("olaylar", kesit="hazir")` |
| Kesit alınamadı | hata (bordo, kapanmaz) | `Kesit alınamadı: {neden}` ("Kesit alınamadı: Yayın kaydı bulunamadı") | "#006 · RRaenee" | [Tekrar Dene] [Detay]; ≥3 başarısız bir arada → tek toast "3 kesit alınamadı" |
| Kick engelledi (30 dk) | uyarı | `Kick kesit indirmeyi engelledi` | "30 dk sonra (14:20) tekrar denenecek." | — |
| Motor duraklatıldı (3 engel) | hata (bordo, kapanmaz) | `Otomatik kesit duraklatıldı` | "Kick 3 kez engelledi. Chat dinleme etkilenmedi." | [Devam Et] [Ayrıntı] |
| Motor devam etti | bilgi | `Otomatik kesit devam ediyor` | "Kuyrukta 2 kesit var." | — |
| Toplu ekleme | bilgi | `3 olay kuyruğa eklendi` | "Önce güç puanı yüksek olan iner." | — |
| İzleyici klibi başarısız | (toast yok; yalnız Olay Detay'da çip) | | | |

- Zil türleri (§10) şunlarla genişler: kesit hazır, kesit alınamadı, kesit duraklatıldı. Zil satırı ikonları: `check-circle-2` (yeşil), `x-circle` (`#FF7A90`), `pause` (turuncu).
- **Sistem bildirimi** (`notify-send`, pencere arkadaysa; yalnız `bildirim.kesit_hazir` açıksa; "kesit alınamadı" ve "duraklatıldı" her zaman gider): başlık `Olay Anı · #006 hazır`, gövde `RRaenee · 4,2x · taslak hazır`. Yeni an bildirimi (§10) ayrı, aynı kalır.
- §9.4 Bildirimler bölümüne bir anahtar: **`Kesit hazır olunca bildir`** (varsayılan **Açık**) → `bildirim.kesit_hazir`.

### 16.8 Durum özeti (tüm yeni yüzeyler)
| Durum | Davranış |
|---|---|
| Yükleniyor | kapak, çip, kart, kuyruk kartı, klip listesi ve oynatıcı iskelet; 10 sn'den uzunsa "Biraz uzun sürüyor… [Tekrar dene]" |
| Boş | kuyruk boş: "Sırada kesit yok."; klip yok: "Bu olayda chat'te klip paylaşılmadı."; hiçbiri "veri yok" yazmaz |
| Hata | satır/kart `basarisiz` çipi + [Tekrar dene]; motor hatası üst çip + bant; liste/ayar okunamazsa `HataPaneli` |
| Çevrimdışı (internet) | kuyruktakiler "İnternet gelince başlar"; indirme olanlar kuyruğa döner; oynatma yerel, etkilenmez |
| Canlı (yayın sürüyor) | kaynak `Canlı yayın (DVR)`; "sonra" kısmı dolana dek `kuyrukta`/"Birazdan başlar"; yayın bitince kayıt hazır değilse `VOD bekleniyor` |
| Motor duraklı / engel | çip turuncu; satırlarda düğme yok; yalnız [Devam Et] (duraklıysa) |

### 16.9 Türkçe metinler (§14'e ekler)
**Düğmeler:** Kesitleri Al · Kesitleri Al (3) · Kesiti Al · Kesiti yeniden al · Yeniden Al · Pencereyi değiştirip al… · Tekrar Dene · Devam Et · Duraklat · Elle kesit ekle · Kesiti değiştir · Kesite Dön · Varsayılan Oynatıcıda Aç · Seçimi Kaldır · Kesiti olmayanları seç ({n}) · Tümünü göster ({n}) · Oynatıcıda aç · Sil · 30 günden eski geniş kesitleri sil · Ayarlar'dan Aç · Ayrıntı.

**Durumlar / çipler:** Kesit yok · Kuyrukta · sıra {n} · İniyor %{n} · İşleniyor · Hazır · Hazır · {kalite} · Başarısız · Engel · {n} dk · Duraklatıldı · Duraklatıldı: engel · VOD bekleniyor · Kapalı · Çalışıyor · Kesit · Çalışıyor · Kesit · İniyor %{n}.
İkinci satırlar: "Elle ekleyebilirsin" · "Sırası gelince başlar" · "Birazdan başlar" · "İnternet gelince başlar" · "{hız} MB/sn · ~{n} sn kaldı" · "Doğrulanıyor…" · "Kapak çıkarılıyor…" · "Taslak hazırlanıyor…" · "{kalite} · {boyut}" · "Alt kalite kullanıldı" · "{saat}'te yeniden denenecek" · "Sonraki deneme {saat}" · "Otomatik kesit duraklatıldı" · "Sen duraklattın" · "{ad} için kapalı" · "Otomatik kesit kapalı".
**Kısa hata nedenleri (≤24 kr.):** Yayın kaydı yok · Bağlantı koptu · Dosya bozuk · Disk dolu · Kick engelledi · Klip açılamadı · Beklenmeyen hata.

**Oynatıcı sekmeleri:** Kesit · Geniş · Tepki · Taslak. İpuçları: "Kesit henüz inmedi." · "Kesit iniyor: %{n}." · "Geniş kesit yok." · "Tepki anı, kesit inince bulunur." · "Taslak, kesit inince hazırlanır." · "Taslak üretilemedi." · "Olay anı {süre}" · "Tepki anı {süre}" · "Tam ekran" · "Sessiz" · "Oynat" · "Duraklat".
**Oynatıcı durumları:** "Kesit sırada bekliyor ({n}. sıra)." · "Kesit iniyor… %{n}" · "Kesit hazırlanıyor…" · "Kesit alınamadı: {neden}." · "Kick engelledi, {saat}'te yeniden denenecek." · "Otomatik kesit duraklatıldı." · "Bu olay için kesit alınmadı." · "Bu video uygulamada oynatılamadı." · "Bu dosya bulunamadı." · "Oynatılıyor: {dosya} · paylaşan {nick}".

**Kesit durum kartı:** KESİT · Kaynak · Canlı yayın (DVR) · Yayın kaydı (VOD) · Elle eklendi · Kalite · Deneme {n} · "Alt kalite kullanıldı ({kalite}). En yüksek kalite 2 denemede alınamadı." · "Hata: {mesaj}" · "Mevcut kesit ve geniş kesit yedeklenip yenileri indirilsin mi?" · "Kick engelledi. {n} dk sonra denenebilir." · "Otomatik kesit duraklatıldı. Önce Devam et." · "Bu saatlik indirme sınırı doldu ({n}/{sınır}). {saat}'te açılır."
**Pencere diyaloğu:** "Kesit penceresini değiştir" · "Olay anına göre kaç saniye alınsın?" · Önce · Sonra · Toplam {n} sn · "Alınacak aralık: VOD {başlangıç} – {bitiş}" · "Bu pencereleri ayarlara da kaydet" · "Mevcut dosyalar yedeklenecek." · "Yayın sürüyorsa 'sonra' kısmı dolana kadar beklenir." · "Önce 5 ile 180 arasında olmalı." · "Sonra 5 ile 120 arasında olmalı." · "Geniş kesit, kesitten kısa olamaz." · "Yeni pencereler sonraki olaylardan itibaren geçerli."
**Klipler:** İZLEYİCİ KLİPLERİ · "{nick} paylaştı" · "Bu olayda chat'te klip paylaşılmadı." · "İzleyici klipleri indirilmiyor." · "Klip listesi okunamadı." · "Klip paylaşılmadı" · "İzleyici klipleri kapalı".
**Dosya listesi:** "Geniş kesit" · "Kapak" · "İzleyici klipleri" · "Kesit otomatik iniyor." · "Kesit inince hazırlanır" · "{n} klip · {boyut}".
**Olaylar:** "2 olayın kesiti zaten hazır ya da sırada, atlanır." · "Seçili olayların hepsinin kesiti hazır ya da sırada." · "{n} olay seçili" · "{n} olay kuyruğa eklendi · önce güç puanı yüksek olan iner." · "Kuyruğa eklendi. Otomatik kesit duraklatıldığı için başlamadı." · "{n} kesit iniyor · {n} kuyrukta · {n} başarısız" · "Otomatik kesit kapalı. Olaylar yine kaydediliyor; kesiti elle ekleyebilir ya da Ayarlar'dan açabilirsin." · "Otomatik kesit duraklatıldı." · Filtre: Kesit · Hazır · İniyor / Kuyrukta · Başarısız · Kapalı / Yok.
**Ana Ekran:** İNDİRME KUYRUĞU · ŞU AN İNEN · SIRADA ({n}) · BUGÜN · "Şu an inen kesit yok" · "Yeni olay yakalanınca otomatik başlar." · "Sırada kesit yok." · "+{n} daha" · "{n} kesit indi" · "{boyut} · {n} başarısız" · "Bu saat {n}/{sınır} indirme" · "Kick engelledi — {n} dk bekleniyor" · "Otomatik kesit kapalı" · "İnternet yok — gelince devam edecek" · "Kesit motoru çalışmıyor: {neden}".
**Üst çubuk paneli:** "Otomatik kesit çalışıyor. Yeni olaylar kendiliğinden iner." · "Kick indirmeyi engelledi. Kibar kalmak için 30 dk bekleniyor ({saat}'ye kadar). Sonra kendiliğinden denenir." · "Kick 3 kez art arda engelledi, otomatik kesit duraklatıldı. Chat dinleme etkilenmedi. Engel sürüyorsa tekrar engellenebilirsin; biraz bekleyebilirsin." · "Otomatik kesit kapalı. Olaylar kaydedilir; kesiti elle ekleyebilirsin." · "Şu an inen biter, yenisi başlamaz."
**Bant E:** "Otomatik kesit duraklatıldı — Kick 3 kez engelledi." · "Chat dinleme etkilenmedi. Kuyrukta {n} kesit bekliyor." · "Diskte yer azaldı ({boş} kaldı) — otomatik kesit duraklatıldı." · "Kesit aracı bulunamadı ({neden}). Otomatik kesit çalışmıyor." · "Düzeldi ✓ Otomatik kesit devam ediyor."
**Ayarlar → Kesit:** Otomatik kesit · "Olay yakalanınca video kesiti kendiliğinden indirilir. Kapatırsan kesiti elle eklersin." · Hangi yayıncılar için · Kesit penceresi · Geniş kesit penceresi · Kalite (En yüksek · 1080p · 720p) · Saatlik sınır · İndirme hızı (Sınırsız · Sınırlı) · KB/sn · "İzleyici klipleri" · "Chat'te paylaşılan Kick klipleri de olay klasörüne (klipler/) indirilir." · DİSK · "Kesitler {boyut} · Geniş kesitler {boyut} · Klipler {boyut} · Boş alan {boyut}" · "Diskte yer azalıyor." · "30 günden eski geniş kesit yok." · "Eski geniş kesitler silinsin mi?" · "30 günden eski {n} geniş kesit silinecek ({boyut} yer açılır). Kesitler, raporlar ve diğer dosyalar silinmez. Bu işlem geri alınamaz." · "{n} dosya silindi · {boyut} yer açıldı." · "Hiçbir yayıncı açık değil; kesit alınmayacak." · "Yüksek sınır, Kick'in seni engelleme riskini artırır." · "Yeni kesit ayarları bir sonraki olaydan itibaren geçerli." · "Kesit ayarları okunamadı." · Bildirim anahtarı "Kesit hazır olunca bildir".
**Toast/zil:** "#006 hazır — taslak hazır" · "#006 hazır — kesit hazır" · "#006 hazır — alt kalite (720p)" · "{n} kesit hazır" · "Kesit alınamadı: {neden}" · "{n} kesit alınamadı" · "Kick kesit indirmeyi engelledi" · "30 dk sonra ({saat}) tekrar denenecek." · "Otomatik kesit duraklatıldı" · "Otomatik kesit devam ediyor" · "{n} olay kuyruğa eklendi" · "#006 kuyruğa eklendi."

### 16.10 Backend alanları ve sözleşme (§15'e ekler; frontend-2 ↔ backend-2)
Alan adları Türkçe, ASCII (`ı`→`i`), zamanlar unix saniyesi (float), sayılar sayı, `None` yok (0 / "" / boş liste). Servis hepsini diskten/kuyruk dosyasından okur; motor çalışmasa da son durum döner.

**`KesitDurumu`** (olay başına; `olay_listele` satırında kısa hâli, `olay_detay`'da tam hâli; ayrıca `kesit_durumu(tarih, no)`):
`durum` (`yok|kuyrukta|iniyor|isleniyor|hazir|basarisiz|engel|duraklatildi|vod_bekleniyor|kapali`) · `yuzde` (0–100) · `hiz_bps` · `kalan_sn` · `sira` (kuyrukta 1,2,3…; diğerlerinde 0) · `asama` ("dogrulaniyor|kapak|taslak|") · `kaynak` (`dvr|vod|elle`) · `kalite` ("1080p60") · `alt_kalite` (bool) · `boyut_bayt` · `sure_sn` · `deneme` (int) · `hata_kodu` (`engel|vod_yok|ag|dosya_bozuk|disk_dolu|bilinmiyor|""`) · `hata_kisa` (≤24 kr.) · `hata` (tam metin) · `sonraki_deneme` (unix, 0=yok) · `engel_bitis` (unix) · `pencere` `{kesit:{once_sn,sonra_sn}, genis:{once_sn,sonra_sn}}` · `isaretler` `{kesit:{olay_sn,tepki_sn}, genis:{olay_sn,tepki_sn}, taslak:{olay_sn, tepki_sn, bolumler:[{ad:"tepki|olay|tepki_tekrar", baslangic_sn, bitis_sn}]}}` (oynatıcı işaretleri) · `kapak_yol` · `kapak_kucuk_yol` (144x256 JPEG) · `klip_sayisi` · `klipler[]`.
`dosyalar` (§15) şu anahtarları kazanır: `kesit_genis.mp4`, `kapak.jpg`, `klipler` (`{sayi, boyut}`); aynı `{durum, boyut, yol, hata_mesaji}` biçimi.

**`KlipKaydi`** (`izleyici_klipleri(tarih, no)` listesi): `dosya` · `yol` · `kucuk_resim_yol` (160x90) · `sure_sn` · `paylasan` (nick) · `paylasan_renk` · `paylasim_zamani` · `cozunurluk` · `boyut_bayt` · `durum` (`kuyrukta|iniyor|hazir|basarisiz|kapali`) · `yuzde` · `hata_kisa` · `kick_url`.

**`KuyrukOzeti`** (`kuyruk_ozeti()`): `aktif` `{tarih, no, yayinci, puan, durum, yuzde, hiz_bps, kalan_sn, asama}` (yoksa boş sözlük, `durum=""`) · `siradakiler[3]` `[{tarih, no, yayinci, puan, sira}]` · `bekleyen_sayi` · `bugun_inen` · `bugun_basarisiz` · `bugun_boyut_bayt` · `saat_kullanim` · `saat_sinir`.

**`MotorDurumu`** (`motor_durumu()`): `durum` (`calisiyor|iniyor|bekliyor_engel|duraklatildi|kapali|hata`) · `neden` (`engel3|kullanici|disk|ayar|arac_yok|ag|""`) · `neden_metni` (tam Türkçe cümle, ör. "Kick 3 kez engelledi.") · `engel_bitis` · `ardisik_engel` (0–3) · `bekleyen_sayi` · `bos_alan_bayt` · `internet_var` (bool). Komutlar: `motor_devam()`, `motor_duraklat()`.

**Komutlar:** `kesit_al(tarih, no, yeniden=False, kesit_once_sn=None, kesit_sonra_sn=None, genis_once_sn=None, genis_sonra_sn=None, genis=True, kesit=True)` (yeniden=True eskileri `onceki/`ye yedekler; sonuç: kuyruğa girdi mi + `reddedildi_nedeni`: `engel|duraklatildi|saatlik_sinir|zaten_var`) · `kesit_toplu_al(liste[(tarih,no)])` → `{eklenen, atlanan}` · `kesit_ilerleme(tarih, no)` · `izleyici_klibi_tekrar(tarih, no, dosya)` · `eski_genis_sil(gun=30, onay=True)` → `{silinen, bayt}`. Olay akışı türleri: `kesit_degisti` (`{tarih, no, durum, yuzde, …}`, en çok saniyede 1), `kesit_hazir`, `kesit_basarisiz`, `motor_degisti`.
**Ayarlar (ek):** `kesit` `{acik: true, yayincilar: {ad: bool}, kesit_once_sn: 25, kesit_bitis_pay_sn: 5, kesit_min_sn: 20, kesit_max_sn: 45, genis_once_sn: 60, genis_sonra_sn: 30, kalite: "en_yuksek|1080|720", saatlik_sinir: 20, hiz_siniri_kbps: 0 (0 = sınırsız), izleyici_klipleri: true}`, `bildirim.kesit_hazir: true`, `disk_kullanimi()` → `{kesit_bayt, genis_bayt, klip_bayt, diger_bayt, bos_bayt, eski_genis_sayisi, eski_genis_bayt}`; `kesit_ayar_dogrula(ayarlar)` → alan başına hata metinleri (§16.6 metinleriyle aynı).
**Olay satırı (liste) kısa alanları:** `kesit_durumu` kısa `{durum, yuzde, sira, kalite, alt_kalite, hata_kisa, sonraki_deneme, engel_bitis}` + `kapak_kucuk_yol` (dosya yoksa ""), böylece liste tek çağrıyla çizilir.

### 16.11 Kısayollar (§13 tablosuna ekler)
| Kısayol | İş |
|---|---|
| D | Olaylar: seçili olaylar için Kesitleri al |
| Ctrl+A | Olaylar: hepsini seç |
| 1 / 2 / 3 / 4 | Olay Detay: Kesit / Geniş / Tepki / Taslak sekmesi |
| Boşluk · ← → · ↑ ↓ · M · F | Olay Detay oynatıcı: oynat/duraklat · 5 sn · ses · sessiz · tam ekran |

---

## 17. Canlı önizleme (v2.2, 2026-11-25)

Amaç: yayıncı kartına bakınca yayının ne durumda olduğunu görmek; Yayıncı Detay'da yayını ve chat'i yan yana izlemek. Önizleme **diske kaydedilmez**, chat dinlemeyi ve kesit indirmeyi yavaşlatmaz (hata olursa sessizce durur, log yazar). Yeni ekran yok: Ana Ekran kartı, Yayıncı Detay, Ayarlar'a bir bölüm, üst çubuğa bir çip. Renk/ölçü/yazı §1'den.

### 17.1 Yayıncı Detay: video + chat yan yana (§5.1'in yerine geçer)
Sayfa yapısı: üstte başlık satırı (§5.1 aynen, [Kick'te aç ↗] sağda). Altında iki sütun:
- **SOL (kaydırılır):** Video kartı → Mesaj hızı grafiği → Yayın bilgileri → Bu yayıncının anları (§5.1.2-5.1.3 aynen, sırası bu).
- **SAĞ (sabit, sayfa kaydırılsa da yerinde; yükseklik = pencere içeriği):** Canlı chat (`ChatAkisi`, §5.1.1).

| Pencere | Kullanılabilir | Sol | Sağ (chat) | Video |
|---|---|---|---|---|
| 1280x800 (S) | 1000 | 580 | 404 | 580x326 (16:9) |
| 1366-1599 (M) | 1100-1350 | oran %58 | kalan (min 404) | sol genişliği, 16:9 |
| 1920x1080 (L) | 1624 | 1000 | 608 | 1000x562 (16:9) |
Boşluk 16, video kartı iç boşluğu 0 (video kenardan kenara, köşe `r_kart`). Video yüksekliği sabit hesaplanır (zıplama yok). 1280x800'de başlık + video + kontrol şeridi + chat başlığı ilk ekranda görünür (56 + 56 + 326 + 44 < 744).

```
| ‹ RRaenee [CANLI]  Valorant · 12,4B izl. · 1:04:12                  [Kick'te aç ↗]    |
|---------------------------------------------------+--------------------------------|
| +-- VİDEO 580x326 (16:9, 360p) -----------------+ | +-- Canlı chat -- [⏸ Durdur] --+|
| |                                               | | |12:41:02 [mod] ali: oha  KEKW ||
| |  (sol üstte) [CANLI]        (sağ üst) [vol-x] | | |12:41:03 [abn] veli: sjsjsj   ||
| |                                               | | |  ... görüntüyle hizalı akar  ||
| +-----------------------------------------------+ | |                              ||
| Görüntü canlıdan 6 sn geride · chat eşitlendi     | |      [Canlıya dön · 34 yeni] ||
| +-- Mesaj hızı ... (§5.1.2) --------------------+ | | 142 msj/dk · 300 mesaj       ||
| +-- Yayın bilgileri / Bu yayıncının anları -----+ | +------------------------------+|
```
**Video kartı:**
- Sağ üstte hoparlör düğmesi 36x36 (`volume-off`, perde zeminli daire): **varsayılan KAPALI**, tek tıkla açılır (`volume-2`); açıkken yanında 72 px ses kaydırıcısı. Ses durumu uygulama oturumunda kalır; yayıncı değişince yine kapalı başlar. Tooltip "Sesi aç" / "Sesi kapat".
- Sol üstte `CANLI` rozeti. Tam ekran, duraklatma, kalite seçimi YOK (canlı akış; kalite sabit 360p30).
- Altında 28 px **eşitleme şeridi** (`t_kucuk`, `yazi2`, solda 6 px nokta): "Görüntü canlıdan 6 sn geride · chat eşitlendi". Geride kalma, oturumdaki en düşük gecikme + 4 sn'yi aşarsa (ya da bu eşiğin üstünde 3 ölçüm art arda) video kendiliğinden canlı uca atlar; videonun üstünde alt ortada 2 sn ipucu çipi: "Canlıya atlandı". Gecikme sayısı 1 sn'de bir güncellenir (±1 sn sallanma gösterilmez; sayı yalnız ≥2 sn değişince yazılır).
- Şerit, chat eşitlenmemişse (kayma > 3 sn) turuncu: "Chat eşitleniyor…".

**Chat (aynı `ChatAkisi`, §5.1.1 kuralları aynen: nick renkleri, rozetler, emote pill'leri, emoji, 300 satır):**
- Hizalama: satırlar **videonun o an oynattığı zamana göre** tutulur; mesajın saati videonun saatine ulaşınca satır tek tek düşer. Böylece "oha" yazıldığında yayıncının tepkisi aynı anda ekranda olur. Beklerken satırlar görünmez (bellekte, ≤15 sn). Video yokken (kapalı/çevrimdışı/hata) chat eski gibi gecikmesiz akar.
- Otomatik kaydırma: en alttayken yeni satır kayar. Yukarı kaydırınca durur; altta `sari` çip **"Canlıya dön · 34 yeni"** (sayı birikenler). Basınca en alta iner, kayma sürer.
- [⏸ Durdur]/[▶ Devam] §5.1.1 gibi.

**Kesit iniyorsa:** eşitleme şeridinin sağında `t_kucuk` `yazi3` küçük not: "Kesit indiriliyor — önizleme düşük öncelikte". Video durmaz ama kesit önceliklidir; video takılırsa "Bağlanıyor…" yalnız video panelinde gösterilir (eşitleme şeridinde değil). Konum geçersizken (video yok/bağlanıyor) eşitleme şeridi gizlidir.

**Video durumları (video kutusu içinde; sessiz, küçük, hata gürültüsü yok):**
| Durum | Görünüm (ortada, `t_kucuk` `yazi2`, 20 px ikon) |
|---|---|
| Yükleniyor / ilk açılış | iskelet + `loader-2` + "Bağlanıyor…" (ilk kare gelince kalkar; 10 sn'yi aşarsa "Biraz uzun sürüyor…") |
| Çevrimdışı | son kapak %50 soluk + "Çevrimdışı · son yayın 3 saat önce"; chat §5.1.1 çevrimdışı hâli; eşitleme şeridi gizli |
| Önizleme tamamen kapalı (Ayarlar) | `eye` 48 px soluk + "Önizleme kapalı" + [Ayarlar'dan aç]; chat normal akar |
| Detay videosu kapalı (Ayarlar) | `eye` + "Detay videosu kapalı" + [Videoyu aç] (tek seferlik, sayfadan çıkınca kapanır; ayarı değiştirmez; `onizleme_adresi(kanal, zorla=True)` çağırır; önizleme tamamen kapalı ya da günlük sınır doluysa yine açılmaz) |
| Veri sınırı doldu | `gauge` + "Bugünkü önizleme sınırı doldu." + [Ayarlar'dan değiştir]; kart kareleri de durur |
| Bağlantı hatası | `wifi-off` + "Görüntü alınamadı. Kendiliğinden yeniden denenecek." (10, 20, 40 sn aralık; tekrar dene düğmesi YOK; en çok 60 sn aralık). Chat etkilenmez, uyarı bandı/toast ÇIKMAZ |
| Yayın bitti (canlıyken) | son kare soluk + "Yayın bitti" |
| Pencere küçüldü / gizlendi / sayfadan çıkıldı | video **tamamen durur** ve bağlantı kapanır (veri harcanmaz). Geri gelince "Bağlanıyor…" (≤10 sn) |
Aynı anda en çok **1** detay videosu çalışır (yalnız açık olan yayıncı). Yayıncı değişince eskisi kapanır.

### 17.2 Ana Ekran kartında canlı kare (§4.1.2'nin "Küçük resim" satırına ekler)
- Yalnız **CANLI** yayıncıda: küçük resim kutusu (16:9, ~160 px yüksek; kaynak 284x160) her **6 sn**'de (ayar: 4/6/10/15/60) taze kareyle değişir. Geçiş **çapraz solma 400 ms** (`InOutCubic`); eski kare sararmaz/yanıp sönmez; yeni kare gelmezse eski kalır.
- Karenin yaşı normalde GÖSTERİLMEZ. Kare 30 sn'den eskiyse (sıklık 60 sn seçiliyse 90 sn) sol altta `t_mikro` etiket: "1 dk önce".
- Çevrimdışı: son kapak %50 soluk (§4.1.2 aynen); canlı kare isteği YOK.
- Pencere küçültülmüş / başka ekran-masaüstünde / gizli iken kare **60 sn**'de bir (görsel fark yok; geri gelince hemen yenilenir).
- O yayıncının **detay videosu açıkken** kartı güncellenmez (zaten gösterilmiyor); detaydan çıkınca ilk kare 1 sn içinde yenilenir.
- Önizleme kapalı / sınır doldu: kart eski gibi (Kick küçük resmi 60 sn, §4.1.2); kutunun sol altında küçük `eye-off` ikonu + tooltip "Önizleme kapalı" ya da "Günlük önizleme sınırı doldu".
- Hata: sessiz, eski kare kalır; 3 dk hiç kare gelmezse Kick küçük resmine döner.

### 17.3 Ayarlar → Önizleme (yeni 10. bölüm, `Kesit`'ten sonra)
Alt menü: `Yayıncılar · Tespit · Kesit · Önizleme · Görseller · Bildirimler · İndirme klasörleri · Başlangıç · Ağ · Webhook / Tünel` (10 bölüm; §9'daki "8 bölüm" 10 olur). Başlık `ÖNİZLEME`; kaydetme çubuğu, Ctrl+S, 960 px kart sınırı §9 gibi.

| Ayar | Anahtar | Kontrol | Varsayılan | Açıklama metni |
|---|---|---|---|---|
| Canlı önizleme | `onizleme.kapali` (ters: anahtar Açık = `kapali: false`) | `Anahtar` | **Açık** | "Kartlarda ve yayıncı sayfasında yayını canlı gösterir. Kapatırsan hiç veri harcanmaz." Kapatınca aşağıdakiler %40 pasif |
| Kart kare sıklığı | `onizleme.kart_sikligi_sn` | segment `4 sn · 6 sn · 10 sn · 15 sn · 60 sn` | **6 sn** | "Ana Ekran'daki yayıncı kartlarında resim bu sıklıkla yenilenir. Seyrek seçersen daha az veri gider." |
| Detay videosu | `onizleme.detay_video` | `Anahtar` | **Açık** | "Yayıncı sayfasında canlı video gösterilir. Kapalıyken yalnız chat akar." |
| Günlük veri sınırı | `onizleme.gunluk_sinir_mb` | `Anahtar` "Sınır koy" + sayı kutusu (88 px) "MB / gün" | **Sınırsız** (kapalı; sayı 0) | "Bugünkü önizleme bu miktara ulaşınca durur. Chat ve kesit etkilenmez. Her gece 00:00'da sıfırlanır." Aralık **10–100.000 MB**; dışı: "10 ile 100.000 MB arasında olmalı" (kırmızı çerçeve + ✕; değer sessizce kıskaca alınmaz, hata varken **[Kaydet] pasif**) |
Kare sıklığı, detay videosu ve sınır, `onizleme.acik` kapalıyken pasif (tooltip "Önizleme kapalı"). Her satırda `rotate-ccw` "Varsayılana dön". Kayıtta toast: "Önizleme ayarları kaydedildi." (yeniden başlatma gerekmez, anında uygulanır).

**Tahmini kullanım kutusu** (`bilgi_soluk` zemin, `info`, `t_govde`, ayarlarla canlı güncellenir; canlı yayıncı sayısı gerçek):
"4 canlı yayıncı · 6 sn → ~90 MB/saat · detay videosu ~330 MB/saat"
Formül: kart = 140 / sıklık_sn MB/saat/canlı yayıncı (6 sn → ~23); detay videosu sabit ~330 MB/saat (yalnız açıkken, 1 yayıncı). Altında `t_kucuk`: "Bugün şimdiye kadar: 142 MB". Hiç canlı yayıncı yoksa: "Şu an canlı yayıncı yok; veri harcanmıyor." Sınır açıksa üçüncü satır: "Sınır 500 MB ise bu hızla ~4 saat 20 dk yeter." (kalan/saatlik toplam). Detay videosu kapalıysa ikinci parça "detay videosu kapalı" olur.

### 17.4 Üst çubuk: veri çipi (§2.3 tablosuna ekler)
Yeni çip `OnizlemeCipi` (32 px), sırası: Dinleyici · Tünel · Kesit · **Önizleme** · Kick · Mesaj bugün · Kayıp · Zil.
| Durum | Çip metni | Görünüm |
|---|---|---|
| Çalışıyor, sınır yok | `Bugün önizleme 142 MB` | `eye` ikonu yazi2 |
| Sınır var | `Önizleme 142 / 500 MB` | sınırın %90'ı aşılınca turuncu `eye` |
| Sınır doldu | `Önizleme durdu · sınır doldu` | turuncu `gauge`, çerçeve `uyari` |
| Kapalı | `Önizleme kapalı` | gri `eye-off` |
Tıklayınca Ayarlar → Önizleme'ye gider (`gezin("ayarlar", bolum="onizleme")`); tooltip "Bugün önizleme için harcanan veri. Sıfırlanma: gece 00:00." Dar modda (§2.3): çip `eye` ikonu + kısa değer ("142 MB"); tam metin tooltip'te; sınır dolunca yazı korunur (ikon + "Sınır doldu"). Yer yetmezse sıra: önce Tünel / Kick / Mesaj çipleri kısalır (yalnız ikon + sayı), sonra breadcrumb gizlenir; önizleme çipi en son kısalır. Uyarı bandı ve zil bildirimi AÇILMAZ (chat'i etkilemez; çip yeter); sınır dolunca tek seferlik toast (bilgi, `uyari` şerit): "Günlük önizleme sınırı doldu. Chat ve kesit çalışmaya devam ediyor." [Ayarlar'a git].

### 17.5 Türkçe metinler (§14'e ekler)
**Düğmeler/etiketler:** Canlıya dön · {n} yeni · Sesi aç · Sesi kapat · Videoyu aç · Ayarlar'dan aç · Ayarlar'dan değiştir · Ayarlar'a git.
**Şerit/ipucu:** "Görüntü canlıdan {n} sn geride · chat eşitlendi" · "Chat eşitleniyor…" · "Canlıya atlandı" · "Kesit indiriliyor — önizleme düşük öncelikte" · "Bağlanıyor…" · "Biraz uzun sürüyor…" · "{n} dk önce".
**Durumlar:** "Çevrimdışı · son yayın {süre} önce" · "Önizleme kapalı" · "Detay videosu kapalı" · "Bugünkü önizleme sınırı doldu." · "Günlük önizleme sınırı doldu" · "Görüntü alınamadı. Kendiliğinden yeniden denenecek." · "Yayın bitti".
**Çip:** "Bugün önizleme {n} MB" · "Önizleme {n} / {sınır} MB" · "Önizleme durdu · sınır doldu" · "Önizleme kapalı".
**Ayarlar:** Önizleme · Canlı önizleme · Kart kare sıklığı · Detay videosu · Günlük veri sınırı · Sınır koy · MB / gün · "Kartlarda ve yayıncı sayfasında yayını canlı gösterir. Kapatırsan hiç veri harcanmaz." · "Ana Ekran'daki yayıncı kartlarında resim bu sıklıkla yenilenir. Seyrek seçersen daha az veri gider." · "Yayıncı sayfasında canlı video gösterilir. Kapalıyken yalnız chat akar." · "Bugünkü önizleme bu miktara ulaşınca durur. Chat ve kesit etkilenmez. Her gece 00:00'da sıfırlanır." · "10 ile 100.000 MB arasında olmalı" · "{n} canlı yayıncı · {sn} sn → ~{a} MB/saat · detay videosu ~{b} MB/saat" · "Bugün şimdiye kadar: {n} MB" · "Şu an canlı yayıncı yok; veri harcanmıyor." · "Önizleme ayarları kaydedildi." · "Günlük önizleme sınırı doldu. Chat ve kesit çalışmaya devam ediyor."
**İkonlar (§1.4'e ekler):** `eye-off`, `gauge` (yeni; `eye`, `volume-2`, `volume-off`, `wifi-off` mevcut).

### 17.6 Bileşenler ve iş bölümü
| Bileşen | Sahip | Not |
|---|---|---|
| `CanliVideo` (libmpv, `QOpenGLWidget`, Wayland render API; 360p30; ses kapalı başlar) | F1 | durma/başlama sinyalleri, gecikme ölçümü, `Bağlanıyor…` |
| `EslemeSeridi` (gecikme + chat eşitleme metni, "Canlıya atlandı") | F1 | |
| `ChatAkisi` hizalı mod (`hizali=True`, video saatine göre tamponlu, "Canlıya dön · n yeni") | F1 | mevcut `ChatAkisi`'nı genişletir |
| Yayıncı Detay yerleşimi (§17.1), `YayinciKarti` canlı kare + çapraz solma (§17.2) | F1 | |
| Ayarlar → Önizleme bölümü + tahmini kullanım kutusu (§17.3) | F2 | |
| `OnizlemeCipi` (üst çubuk) + sınır toast'ı (§17.4) | F2 | |
| §7.1/§16.3.2 S/M yan yana düzen (Olay Detay) | F2 | zaten kodda |

### 17.7 Backend-1'den beklenenler (veri ve sinyaller)
Sözleşmenin tek kaynağı **docs/servis_api.md §14** (fonksiyon, sinyal ve alan adları orada; burada tekrarlanmaz, çelişirse §14 geçerlidir).
- **Ayar adları:** `onizleme.{kart_sikligi_sn, detay_video, kapali, gunluk_sinir_mb}` (0 = sınırsız; aralık 10–100.000 MB). Değişiklik anında geçerli.
- **[Videoyu aç] (tek seferlik):** `onizleme_adresi(kanal, zorla=True)`; önizleme kapalı ya da günlük sınır doluysa yine açılmaz.
- Aşağıdaki liste yalnız arayüzün neye ihtiyaç duyduğunun özetidir (eski ad taslağı):
- **Sayaç:** `onizleme_kullanim()` → `{bugun_bayt, bugun_kart_bayt, bugun_video_bayt, gunluk_sinir_bayt, durdu (bool), tarih}`; sinyal `onizleme_kullanim_degisti` (en çok 5 sn'de bir); sınır dolunca sinyal `onizleme_sinir_doldu` (günde bir kez) ve tüm önizleme durur; gece 00:00 (Türkiye) sıfırlama. `onizleme_tahmin(canli_sayisi, kart_sn)` → `{kart_mb_saat, detay_mb_saat, sinirla_kalan_sn}` (arayüz formülü kendisi yazmasın).
- **Kart karesi:** `kart_kare(kanal)` → `{yol (jpg, 284x160), zaman, yeni (bool)}`; sinyal `kart_kare_hazir(kanal, yol, zaman)`; arayüz pencere durumunu bildirir `onizleme_gorunur(bool)` (görünür değilken 60 sn). `onizleme_detay_acik(kanal | "")` (açıkken o kanalın kart karesi çekilmez). Çevrimdışı kanalda kare çekilmez; `son_kapak_yol` ve `son_yayin_bitis` verilir.
- **Video adresi:** `onizleme_adresi(kanal)` → `{url (360p), gecerli_bitis, pdt_ilk (unix, saat farkı düzeltilmiş: oynatıcı time-pos=0 anının Kick saati), saat_farki_sn}`; adres ~8 dk'da kendiliğinden tazelenir, sinyal `onizleme_adresi_degisti(kanal)` (arayüz `loadfile` ile canlıya geçer, seek değil). Video baytı sayacı için `onizleme_bayt_bildir(kanal, bayt)` (libmpv'den) ya da proxy sayacı — hangisi olacağını backend-1 seçer.
- **Hizalı chat:** canlı chat satırları Kick `created_at` zamanıyla (video saati ile aynı eksen) gelir; `onizleme_konum(kanal, kick_zamani)` arayüzden bildirilir; `canli_geride_sn(kanal)` (gecikme, 1 sn'de bir) ve `chat_kaymasi_sn(kanal)`; sinyal `canliya_atlandi(kanal)`.
- **Durum:** `onizleme_durumu(kanal)` → `calisiyor | kapali | detay_kapali | sinir_doldu | hata | cevrimdisi`; `kesit_iniyor` (bool, "düşük öncelikte" notu için `motor_durumu` yeter).
- **Güvenlik:** önizleme hata verirse yalnız log + sessiz durum; chat dinleme, kesit indirme ve uyarı bandı hiç etkilenmez. Testlerde ağ yok: sahte kare/adres üreten `sahte` mod.

---

## v3 (2026-11-30) — Büyük hedef ekranları

Bu bölüm §1-§17'yi silmez; üstüne ekler. Çelişki olursa **v3 geçerlidir**. Renk, tipografi, boşluk, köşe, ikon, hareket, bileşen adları §1-§3'ten aynen alınır (yeni ham hex yok). Yeni ikonlar (Lucide): `youtube`, `history`, `scissors`, `wand-2`, `crop`, `calendar-clock`, `key-round`, `heart`, `badge-info`, `circle-help`, `monitor-play`.

### v3.0 Genel kurallar

**Menü artık 5 öğe** (Ctrl+1…5): Ana Ekran · Olaylar · YouTube · Geçmiş yayınlar · Ayarlar. "Hakkında" ayrı sekme DEĞİL: menünün en altında (sürüm yazısının yerinde) `v0.1.0 · Hakkında` bağlantısı ve Ayarlar'ın son bölümü. Başka yeni ekran yok.

**v3'te değişenler**
| Eski kural | v3 |
|---|---|
| §2.2 menü 3 öğe | 5 öğe; alt satır `v0.1.0 · Hakkında` |
| §7 Olay Detay yalnız ham kesit | üstte ham, altında "Neden olay?" + katlanır "Oto edit" |
| §6/§16.2 Olaylar sırası "saat" | varsayılan sıra puan; "Videoluk / Tümü" sekmeleri (CLAUDE.md kararı) |
| §2.3 Tünel çipi "Adres değişti" | Bağlantı çipi (v3.8): sağlayıcı + sabit/değişken |
| §3.3 adres değişti bandı | aynı bant; metni "panelde güncelle: <adres>" (ngrok sabitken bant hiç çıkmaz) |
| §1.4 boş alan | "Veri yok" yazısı YASAK (v2 kuralı korunur, v3'te her ekran için metin yazıldı) |

**Boş alan kuralı (tek şablon):** hiçbir kart/liste "Veri yok", "—" ya da boş kutu göstermez. `BosDurum`: 48 px soluk ikon + tek cümle "ne oldu, ne yapılır" + en çok 1 düğme. Yükleniyor = `Iskelet` (10 sn sonra "Biraz uzun sürüyor… [Tekrar dene]"). Hata = `HataPaneli` (başlık + neden + [Tekrar Dene] [Ayrıntı]). Taklit = üstte `Rozet("Deneme verisi", bilgi)` + 1 satır "Gerçek hesap bağlı değil; gördüklerin örnektir." (dolgu değil, mavi ince bant, 32 px).

**Duyarlı sınıflar (v3, içerik genişliği = pencere − menü 232; 800 px pencerede menü 64 px'e daralır, yalnız ikon):**
| Ad | Pencere | İçerik | Kural |
|---|---|---|---|
| `XS` | 800–1023 | 736–959 | menü ikon-only (64), tek sütun, kenar 16, sağ paneller alta iner, tablo → kart satırı, çipler kısaltılır (`Dinliyor`), ikincil düğmeler "Daha fazla ▾" |
| `S` | 1024–1365 | §2.4 | iki sütun |
| `L` | ≥1366 | §2.4 | tam düzen; içerik en çok 1800 |
Min pencere 800x600 (v2'deki 1280x800 yerine). Düğme/sayı/saat kesilmez (§2.5). Kısaltılan çip: ilk 24 karakter + "…" ve ipucu. Tüm yeni ekranlarda ilk görünüm (kaydırmasız) = amaç + ana düğme.

**Ortak v3 bileşenleri** (hepsi `arayuz/ortak/v3_bilesenler.py`, sahip F1; F2 yalnız kullanır, değiştirmez; istek patrona):
- `PuanRozeti(puan, boyut)` yuvarlak 0-100: ≥70 `sari` dolgu + `yazi_ters`; 50-69 `sari` çerçeve; <50 `cizgi_guclu` çerçeve + `yazi2`. Altında/yanında 12 px kısa gerekçe, tooltip tam gerekçe. `puan=None` → gri "Hesaplanıyor…" / `[Puanla]` düğmesi (v3.2).
- `ZamanCubugu(sure, isaret_sn=None, tutamaclar=0|2, saniye_degisti)` 8 px yükseklik `yukseltilmis` çubuk, `marka` doluluk, `sari` elmas işaret; 2 tutamaçta aralık `marka_soluk`; tutamak 20 px, klavye ←/→ 1 sn, Shift 10 sn.
- `KuyrukSatiri(kucuk, baslik, durum, yuzde, alt_metin, eylemler)` tek tanım, YouTube yükleme + geçmiş indirme + oto edit ilerlemesi kullanır. Yükseklik 64 (XS'de 2 satır, eylemler `ellipsis`).
- `SinirKutusu(baslik, maddeler, ikon)` `bilgi_soluk` zemin, 1 px `bilgi` %40, sol 3 px `bilgi` şerit; katlanır ("Ayrıntı ▾").
- Onay diyalogu yeni yazılmaz: §3 `Onay` (F2'nin) kullanılır; F1 gerektiğinde onu içe aktarır, değiştirmez.
- `SahteVeriBandi(metin)` taklit bandı (üstte). `HesapYokKarti(baslik, metin, dugme)` = `BosDurum` + birincil düğme.

### v3.1 Olay Detay v3 (F2: `arayuz/ekranlar/olay_detay.py` + `olay_detay_v3.py`)
**Amaç:** "Bu an paylaşmaya değer mi, neden?" sorusunu tek bakışta yanıtla; ham ve edit dosyasını ayır.

Sıra (yukarıdan aşağı, tek sütun kaydırma; L'de 2 sütun): ① başlık+dosya şeridi ② ham oynatıcı ③ Neden olay? ④ Oto edit (katlanır) ⑤ YouTube'a hazırla ⑥ §7/§16.3 eski bölümler (chat, dosya listesi, etiket) değişmeden altta.

```
XS 800x600 (içerik 736, tek sütun)
+--------------------------------------------------------------+
| < Olaylar   #006 · rraenee · 00:48:12        (78) Videoluk   |
+--------------------------------------------------------------+
| HAM KESİT  kesit.mp4 · 1080p60 · 38 sn      [Klasörü aç]     |
| +----------------------------------------------------------+ |
| |                  oynatıcı 16:9                           | |
| +----------------------------------------------------------+ |
| |>  0:21 / 0:38  ==========*====<>=====   [Asıl an burada] | |
| +----------------------------------------------------------+ |
| NEDEN OLAY?                                    (78) PUAN     |
| "Yayıncı kendi ettiği küfürden sonra kahkahaya boğuldu."     |
| Kesitte 0:21 · [0:21'e atla]                                 |
| KANCA: "Bunu kimse beklemiyordu"                  [Kopyala]  |
| i Chat kaydı yok; ses, görüntü ve transkriptle değerlendirildi.|
| > OTO EDİT (isteğe bağlı)         edit yok   [Hazırla ▾]     |
| [YouTube'a hazırla]                                          |
+--------------------------------------------------------------+

L 1920x1080 (içerik 1688; sol 2/3 video, sağ 1/3 kartlar)
+-------------------------------------------+-----------------------+
| HAM KESİT  oynatıcı (16:9, ≤1000 px)      | NEDEN OLAY?  (78)     |
|                                           | gerekçe 3-4 satır     |
| zaman çubuğu + işaretler                  | 0:21'e atla / Kanca   |
+-------------------------------------------+-----------------------+
| OTO EDİT  [Üret]  seçenekler (satırda)    | oto_edit.mp4 (dikey)  |
+-------------------------------------------+-----------------------+
```

**Dosya şeridi (her zaman görünür):** iki çip yan yana. `Ham: kesit.mp4` (nokta `canli`, "hiç değişmez" tooltip) ve `Edit: oto_edit.mp4` (yoksa gri "henüz yok"). Oynatıcı başlığında hangi dosyanın oynadığı yazar: `HAM KESİT · kesit.mp4` ya da `OTO EDİT · oto_edit.mp4`; iki oynatıcı asla aynı kutuda karışmaz (edit ikinci oynatıcı, dikey 9:16, ham yanında/altında).

**"Neden olay?" kartı (`NedenOlayKarti`):**
- Sol: `PuanRozeti` 64 px + etiket "Video değeri". Yanında satır: `Videoluk` rozeti (≥ eşik; eşik `videoluk_esigi()`).
- Gerekçe: `t_govde`, ≤4 satır, "Devamı". Altında iki küçük çubuk "Sinyal 39 · Yapay zekâ 81" (yalnız L'de; tooltip "Chat, ses ve görüntü sinyali / yerel model yorumu").
- Zaman çubuğunda `saniye` işareti (sarı elmas); düğme `[0:21'e atla]` (oynatıcıyı o saniyeye götürür ve oynatır). `saniye=None` ise düğme yok, metin "Tam saniye belirlenemedi."
- Kanca cümlesi: tırnaklı, `t_baslik2`, yanında `[Kopyala]` ("Kanca kopyalandı ✓").
- Chat yoksa (`chat_var=False`): `SinirKutusu` bilgi: "Chat kaydı yok; ses, görüntü ve transkriptle değerlendirildi."
- Durumlar: değerlendirilmedi → `BosDurum` "Bu an henüz puanlanmadı." + `[Şimdi puanla]` (`video_degeri_hesapla`); hesaplanıyor → `Iskelet` + "Puanlanıyor… (bu iş düşük öncelikte, bilgisayarı yormaz)"; hata (`llm_hata`) → bordo mini panel "Yapay zekâ yorumu alınamadı. Puan yalnız ses ve chat sinyalinden." + `[Tekrar dene]`; LLM kapalı → bilgi "Yapay zekâ yorumu kapalı (Ayarlar → Modeller)."

**Oto edit bölümü (`OtoEditBolumu`, varsayılan KATLANMIŞ; başlık satırı `wand-2` "Oto edit — dikey, altyazılı sürüm" + sağda durum çipi):**
```
> OTO EDİT   Dikey 1080x1920 · altyazılı · ham kesit değişmez   [Hazırla]
  Seçenekler:  [x] Altyazı  [x] Yakınlaştırma  [x] Boşlukları kes  [x] Chat yorumları
  Yüz kamerası:  Otomatik bulundu ✓   [Kutuyu düzelt…]
  [oto_edit.mp4 oynatıcı 9:16]   [Klasörü aç]  [Yeniden üret]
```
- Seçenekler dört `Anahtar`; hepsi açık varsayılan (Ayarlar → Oto edit'ten). Değiştirince `[Yeniden üret]` etkinleşir.
- Düğmeler: `[Hazırla]` (birincil, edit yokken) → üretirken `KuyrukSatiri` benzeri ilerleme "Altyazı hazırlanıyor… %42" (adımlar: Kelimeler çözülüyor · Boşluklar kesiliyor · Yerleşim · Kodlama) + `[Vazgeç]`. Bittince `[Yeniden üret]` (ikincil; "Aynı ayarla farklı çeşitlilik için yeni tohum" tooltip), `[Klasörü aç]`, `[YouTube'a hazırla]` ham yerine edit'i seçer.
- **Yüz kamerası düzeltme (`YuzKutusuDiyalogu`, 720 px diyalog):** kesitten tek kare gösterilir, üzerinde sürüklenebilir/boyutlanabilir dikdörtgen (`sari` 2 px, 8 tutamak 12 px, dışı `perde`); sağda küçük önizleme "Dikeyde böyle görünür" (kamera üstte, oyun altta). Düğmeler: `[Kamera yok]` (kamerasız yerleşim), `[Otomatiğe dön]`, `[Vazgeç]`, `[Kaydet ve yeniden üret]`. Kutu kaynak piksel oranına çevrilir.
- Durumlar: kesit yok → düğme devre dışı + ipucu "Önce kesit inmeli."; hata → "Edit hazırlanamadı: <neden>" + `[Tekrar dene]` `[Ayrıntı]`; model yoksa altyazı kapalı uyarısı "Altyazı modeli yüklü değil, altyazısız hazırlanır. [Modelleri indir]"; "atlandi" (aynı ayar) → "Bu ayarla zaten hazırlandı." + `[Yine de yeniden üret]`.
- Hizmet: `medya.oto_edit_uret(klasor, ayar, ilerleme)`, `oto_edit.json.yerlesim.yuz_kutusu` okuma, `ayar={"yuz_kutusu":..., "zorla":True}`.

**`[YouTube'a hazırla]` (birincil, bölüm altı sağ):** edit varsa menü "Oto edit sürümünü / Ham kesiti" sorar (`Onay`), sonra YouTube sekmesinde Yükleme Düzenleyici'yi `gezin("youtube", olay=(tarih,no), dosya=...)` ile açar; hiçbir şey yüklenmez. Altında 12 px `yazi2`: "Bu düğme yalnız taslak hazırlar. Yüklemek için YouTube sekmesinde 'Yükle'ye basmalısın."

**Servis eşlemesi:** `olay_nedeni(tarih,no)`, `video_degeri_hesapla`, `video_degeri_durumu`, `an_isaret` (var olan), `medya.oto_edit_uret`, `oto_edit.json`.

### v3.2 Olaylar listesi v3 (F2: `arayuz/ekranlar/olaylar.py`)
**Amaç:** Günün anlarını en değerliden başlayarak gör; hiçbirini gizleme.
```
XS 800x600
+--------------------------------------------------------------+
| Olaylar            [Videoluk (7)] [Tümü (23)]     [Yenile]   |
| [Bugün v] [Yayıncı v]  [Daha fazla filtre v]                 |
| (78) 006 rraenee 00:48  Kendi küfründen sonra kahkaha  Kesit✓|
| (64) 011 elraenn 01:12  Chat aynı anda "oha" yazdı     İniyor|
| ( —) 019 pintipanda     Puanlanmadı          [Puanla]        |
+--------------------------------------------------------------+
L 1920x1080: sütunlar: Puan | # | Yayıncı | Saat | Gerekçe (kısa, 1 satır) | Güç | Kesit | Etiket | eylemler
```
- Varsayılan sekme "Videoluk", sıra **puana göre azalan**; "Tümü" sekmesi aynı sırayı, eşik altı olaylarla verir. Sekme sayıları canlı. Sekme ipucu: "Videoluk: puanı en az 50 olanlar. Hiçbir olay silinmez; 'Tümü'nde hepsi durur."
- Sıra seçici (sağ üst): `Puana göre` (varsayılan) · `Saate göre` · `Güç puanına göre`.
- Satır: `PuanRozeti` (28 px, S/L'de rakam; XS'de rakam + renk) + 1 satır gerekçe (`t_kucuk yazi2`, `ElideRight`, tooltip tam gerekçe + "Kesitte 0:21") + mevcut kesit çipi, etiket, eylemler (§16.2).
- Puansız satır: rozet yerine soluk "Puanlanmadı" + satır sonunda `[Puanla]` (tek olay) ; üst çubukta `[Hepsini puanla]` (`video_degeri_hesapla`); çalışırken "Puanlanıyor… 4/23".
- Durumlar: yükleniyor → 6 `Iskelet` satır; Videoluk boş → `BosDurum` "Bugün videoluk bir an çıkmadı." + `[Tümü'ne bak]`; Tümü boş → "Bugün henüz olay yok. Dinleyici açık ve yayın sürüyorsa yeni anlar burada belirir." + `[Dinlemeyi Başlat]` (kapalıysa); hata → `HataPaneli` "Olaylar okunamadı."; taklit gerekmez.
- Servis: `olaylari_puana_gore(gun, yayinci, sadece_videoluk)`, `videoluk_esigi()`, `video_degeri_durumu()`.

### v3.3 YouTube paneli (F2: `arayuz/ekranlar/youtube.py`, `youtube_duzenleyici.py`, `youtube_kuyruk.py`)
**Amaç:** Kanalın durumunu görmek ve hazırlanan videoyu, kullanıcı isteyince, YouTube'a yüklemek. **Otomatik yükleme yoktur.**

Üstte her zaman görünen güvence şeridi (28 px, `canli_soluk`, `shield-check`): "Hiçbir şey kendiliğinden yüklenmez ya da yayınlanmaz. Yüklemeler Gizli başlar. Bu program YouTube'dan hiçbir şey silmez."

```
XS 800x600 (tek sütun, bölümler kaydırılır)
+--------------------------------------------------------------+
| YouTube          Kanal: Olay Anı Kesit  o Bağlı   [Ayrıl v]  |
| (guvence seridi)                                             |
| [Abone 1.240] [İzlenme 58.300] [Video 34]                    |
| KUYRUK (2)                          [+ Kesit seç]            |
| [kare] Başlık…        Zamanlı 21:30  [Zamanla…][Yükle][⋯]   |
| [kare] Başlık…        Yükleniyor %42 [Durdur]                |
| SON VİDEOLAR (tablo → kart satırları, 5)                     |
| 48 SAAT (grafik 160 px)    KOTA ▓▓░░ %2 · Sınırlar ▾         |
+--------------------------------------------------------------+
L 1920x1080: sol 2/3 = kuyruk + son videolar tablosu; sağ 1/3 = özet kartları (3x1) + 48 saat grafiği + kota + Sınırlar kutusu
```
**Hesap bağlı değil (`HesapYokKarti`, panel yerine ya da üstüne):** başlık "YouTube hesabın bağlı değil". Metin: "Videoları buradan yükleyebilmek ve kanal bilgilerini görmek için Google'dan indirdiğin anahtar dosyasını seç, sonra hesabını bağla." Adımlı küçük liste: ① `[Google dosyasını seç]` (dosya diyaloğu `.json`) → "Dosya kaydedildi ✓" ② `[YouTube'u bağla]` (tarayıcı açılır; bekleme: "Tarayıcıda izin ver, sonra buraya dön…" + `[Vazgeç]`). `[Nereden alırım?]` yardım bağlantısı (docs/SENIN_YAPACAKLARIN.md özeti). Altında `SinirKutusu` "Test modunda bağlantı 7 günde bir yenilenir." Panel altında soluk örnek veri (taklit bandı: "Gerçek hesap bağlı değil; gördüklerin örnektir."), yükleme düğmeleri devre dışı, ipucu "Önce YouTube'u bağla."
- `yeniden_baglan` durumu: sarı-turuncu bant "YouTube bağlantının süresi doldu. [Yeniden bağla]"; `kalan_gun ≤ 2`: "Bağlantın 2 gün içinde sona erecek. [Şimdi yenile]" (Test modunda 7 gün).

**Bağlıyken bölümler:**
1. **Kanal özeti** 3 `SayacKutusu`: Abone (`abone_gizli` ise "Gizli"), İzlenme, Video sayısı. Üstte kanal adı + `[Kanalı aç]` + `[Bağlantıyı kes]` (onay: "Bağlantı yalnız bu bilgisayardan kaldırılır. YouTube'daki videoların etkilenmez." [Vazgeç] [Bağlantıyı kes]).
2. **Yükleme kuyruğu** (aşağıda).
3. **Son videolar** tablosu (Küçük resim 56x32 · Başlık · Tarih · Gizlilik rozeti · İzlenme · Beğeni · Yorum · `external-link`). XS'de kart satırı, ikincil sayılar altta.
4. **48 saat performansı** `HizGrafigi` ailesi (§1.4.1): saatlik artış `BarGraphItem`, çizim ≤1 Hz (veri 60 sn'de bir okunur, çizim değişmeyince yenilenmez); video seçici açılır liste. Altında 12 px: "İzlenme sayıları YouTube'dan gecikmeli gelir; saatlik değerler bizim anlık kayıtlarımızdır." Veri yoksa `BosDurum` "Henüz 48 saatlik kayıt birikmedi. Program açık kaldıkça saatte bir kayıt alınır."
5. **Kota göstergesi:** çubuk `kullanilan / 10.000 birim`, altında "Bugün yaklaşık 200 birim kullanıldı · sıfırlanma 10:00". ≥%80 turuncu.
6. **Sınırlar kutusu** (`SinirKutusu`, katlanır, `sinirlar.metinler()`): sırayla `gizli_kilit` ("Google doğrulamasından geçmemiş uygulamaların yüklemeleri YouTube tarafından Gizli'ye kilitlenebilir."), `kota` (günlük 10.000 birim; bir yükleme yaklaşık 100 birim), `token_7_gun`, `analytics_gecikme`, `otomatik_yok`. Metinler kodda `sinirlar.py`'den okunur; burada yazı sabitlenmez.

**Yükleme kuyruğu (`YuklemeKuyrugu`, `KuyrukSatiri` kullanır):**
| Sütun | İçerik |
|---|---|
| Küçük resim | 64x36 (`kucuk_resim`; yoksa `image-off`) |
| Başlık | tek satır, ≤60 sayaç yoksa kırmızı nokta |
| Durum rozeti | Taslak · Zamanlı · Yükleniyor · Durdu · Kesildi · Tamam · Hata · Gecikti |
| İlerleme | çubuk + "%42 · 18 / 43 MB" |
| Saat | "Bugün 21:30" (zamanlıysa) |
| Eylemler | durumdan göre |
Düğmeler (duruma göre, devre dışı olanlar ipucu söyler): **taslak** `[Yükle]` (birincil) `[Zamanla…]` `[Düzenle]` `[Kuyruktan çıkar]`; **zamanlı** `[Zamanlamayı iptal]` `[Şimdi yükle]` `[Düzenle]`; **yükleniyor** `[Durdur]`; **durdu/kesildi** `[Devam]` (kaldığı yerden) `[Kuyruktan çıkar]`; **tamam** `[YouTube'da aç]` `[Kuyruktan çıkar]`; **gecikti** (saat 30 dk'dan fazla geçti): "Zamanı geçti, kendiliğinden başlamadı." `[Şimdi yükle]` `[Yeni saat…]`. XS'de ana eylem görünür, kalanı "Daha fazla ▾".
- `[Yükle]` tıklayınca gizlilik Gizli ise doğrudan başlar (tek tık, ama "Yükle" yazısı kullanıcı kararıdır); Gizli dışıysa **Onay**: başlık "Bu video herkese açık olacak" / "Yükleme bittiğinde video YouTube'da <Herkese açık|Listelenmemiş> olarak görünür. Emin misin?" [Gizli bırak] [Evet, <Herkese açık> yükle]. Varsayılan odak `[Gizli bırak]`.
- `[Zamanla…]`: küçük diyalog tarih + saat, "Program o saatte açıksa yükler; kapalıysa başlatmaz, sana haber verir. YouTube'a zamanlama gönderilmez." [Vazgeç] [Zamanla]. Kuyruk üstünde sabit not: "Zamanlama yalnız bu programda tutulur. Saat gelince program açık olmalı."
- Durumlar: kuyruk boş → `BosDurum` "Kuyruk boş. Bir olayın detayında 'YouTube'a hazırla'ya bas ya da [+ Kesit seç]." ; yükleme hata → satırda bordo "Yüklenemedi: <neden>" `[Tekrar dene]`; yükleme sırasında program kapanırsa `kesildi` "Yarım kaldı; Devam'a basarsan kaldığı yerden sürer."; kota dolu → `Yükle` devre dışı "Bugünkü kota doldu; yarın <saat>'te yenilenir."

**Yükleme düzenleyici (`YuklemeDuzenleyici`, sağdan çekmece 560 px; XS'de tam ekran):**
```
+- Yüklemeyi düzenle -------------------------------- [x] -+
| Video: oto_edit.mp4 (dikey, 38 sn)        [Önizle]       |
| Başlık                                      42 / 60      |
| [__________________________________________]  [Yeni öneri]|
| Açıklama                                                 |
| [ ilk 2 satır ... / yayıncıyı öven metin /               |
|   linkler / "Bu kanal bir kesit/hayran kanalıdır..." ]   |
| ! "resmi" kelimesi yayıncıyla bağlantı izlenimi verebilir|
| Etiketler  (oha) (yayın kesiti) (kick) (+ ekle)          |
| Küçük resim  [k1][k2][k3][k4][k5][k6]  [Dosya seç…]      |
| Gizlilik  (o) Gizli  ( ) Listelenmemiş  ( ) Herkese açık |
| [Vazgeç]   [Taslağı kaydet]   [Kuyruğa ekle]             |
+----------------------------------------------------------+
```
- **Başlık** sayaç `42 / 60`; 55+ turuncu, >60 bordo + "Başlık en fazla 60 karakter olmalı."; tamamı büyük harf uyarısı.
- **Açıklama:** çok satırlı, 8 satır yükseklik; altta canlı denetim listesi (`denetle_taslak`): her uyarı `alert-triangle` + cümle (ör. "'Resmi' ya da 'onaylı' gibi ifadeler kanalın yayıncıyla bağlantılı olduğunu düşündürebilir. Kaldır." ; "Açıklamada 'Bu kanal bir kesit/hayran kanalıdır' cümlesi yok."). Uyarı yükleme ENGELLEMEZ ama `[Kuyruğa ekle]` yanında "2 uyarı var" gösterir. Yayıncı övgüsü + linkler ayrı katlanır "Teşekkür ve bağlantılar ▾" (içerik Ayarlar şablonlarından, her videoda farklı).
- **Etiketler:** `Cip` listesi (≤12; her çipte ×), girişe yazıp Enter; sayaç "8 / 12". Çip >24 karakterde "…".
- **Küçük resim:** `adaylar()` kareleri 6 küçük resim (yatay 1280x720 / dikey) seçilebilir (seçili `sari` çerçeve), `[Dosya seç…]` (≤2 MB, "1280x720'ye getirilir"). Seçilmezse "Otomatik: kesit ortasından kare".
- **`[Yeni öneri]` (LLM):** yükleniyor "Öneri hazırlanıyor… (yerel yapay zekâ, birkaç sn)"; 3 başlık seçeneği küçük sekme "Öneri 1 / 2 / 3"; kullanıcı seçer, düzenler. LLM yoksa: "Yapay zekâ kapalı; hazır şablondan sade bir öneri getirildi." Hata: "Öneri üretilemedi. Elle yazabilirsin. [Tekrar dene]". Önceki yazılanların üstüne yazmadan önce onay: "Elle yazdıklarının üzerine yazılsın mı?" [Hayır] [Evet].
- **Gizlilik:** radyo; varsayılan `Gizli` (kilit ikonu). Diğerleri seçilince satır altında turuncu 12 px "Bu seçimle video yüklendiğinde başkaları görebilir." Seçim `gizlilik_ayarla(id, deger, kullanici_secti=True)`.
- `[Kuyruğa ekle]` yalnız kuyruğa koyar ("Kuyruğa eklendi. Yüklemek için 'Yükle'ye bas." toast). Düzenleyici hiçbir yerde "Yayınla" demez.
- Servis: `kimlik.istemci_gizli_kaydet / baglan_arka_planda / baglan_isi / durum / baglantiyi_kes`, `panel.ozet/kanal_ozeti/son_videolar/performans_48s/kota_durumu`, `kuyruk.*`, `yukleme.yukle_baslat/yukle_durdur/dogrula`, `kucuk_resim.adaylar/kullanici_dosyasi`, `oneri.taslak_uret/denetle_taslak/kanal_linkleri`, `sinirlar.metinler`, `guvenlik.kontrol`. `panel.anlik_tik` ve `kuyruk.zamanlayici_baslat` arayüz açılışında bir kez bağlanır (60 sn / 20 sn).

### v3.4 Geçmiş yayınlar (F1: `arayuz/ekranlar/gecmis.py`, `gecmis_aralik.py`)
**Amaç:** Yayıncıların eski yayınlarını görmek, istediğini indirmek, boştayken kendiliğinden taranmasını yönetmek.
```
XS 800x600
+--------------------------------------------------------------+
| Geçmiş yayınlar     Yayıncı [Burak Oyunda v]     [Yenile]    |
| (o) Boşta tarama: Açık · canlı yayın var, beklemede  [Kapat] |
|     Bugün tarama 120 MB / 3 GB  ▓░░░░                        |
| [kare] Başlık…  12 Kas · 3 sa 12 dk  [Taranmadı]            |
|        [Tamamını indir] [Aralık seç…]                        |
| [kare] Başlık…  10 Kas · 1 sa 05 dk  [Tarandı ✓ 3 an]       |
| İNDİRMELER (1)  Burak 01a1f05a… %42 · 2 dk kaldı  [Durdur]   |
| > CANLI KAYIT (isteğe bağlı)                                 |
+--------------------------------------------------------------+
L 1920x1080: sol 2/3 VOD listesi (kart ızgarası 2 sütun), sağ 1/3 üstte Boşta tarama kartı, altta İndirme kuyruğu, altta Canlı kayıt
```
- **Yayıncı seçici:** `Segmented` çipler (≤6 yayıncı; fazlası açılır liste). Canlıysa adın yanında yeşil nokta.
- **VOD satırı:** küçük resim 160x90, başlık (2 satır), tarih (`12 Kas 2026`), süre (`3 sa 12 dk`), izlenme, rozet: `Taranmadı` (gri), `Taranıyor` (mavi), `Tarandı · 3 an` (yeşil ✓; tıklayınca Olaylar o yayıncı/VOD'a süzülür), `İndirildi` . Canlı VOD (devam eden yayın) `Canlı` rozeti ve indir düğmesi yerine "Yayın sürüyor; bitince indirilebilir."
- **`[Tamamını indir]`:** uyarı çubuğu (dokunmadan önce satır içi): "Tahmini boyut ~4,2 GB. İnternetin yavaş, bu uzun sürebilir." onay `Onay` (>1 GB'de). **`[Aralık seç…]`** `AralikDiyalogu` (720 px): üstte VOD küçük resmi, `ZamanCubugu(tutamaclar=2)`, altında iki saat girişi `Başlangıç [0:49:15]` `Bitiş [0:49:45]` (`H:MM:SS`, çubukla senkron), "Seçilen: 30 sn · tahmini 38 MB" ; en az 5 sn uyarısı "En az 5 saniye seçmelisin." [Vazgeç] [Kuyruğa ekle].
- **İndirme kuyruğu:** `KuyrukSatiri`; durumlar Kuyrukta · İniyor · Hazır · Hata · İptal; `neden` metinleri: `kesit_oncelik` "Önce kesitler iniyor, sıranı bekliyor"; `engel_bekle` "Kick bir süre yavaşlamamızı istedi; 30 dk sonra denenecek"; `saatlik` "Saatlik sınıra ulaşıldı"; `engel3` "Üst üste engel geldi, indirmeler durdu. [Devam ettir]". Hazır: `[Klasörü aç]`.
- **Boşta tarama kartı:** `Anahtar` "Boşta tarama" (açık/kapalı) + durum cümlesi `tarama_durum()`'dan: `kapali` "Kapalı. Açarsan hiçbir yayıncı canlı değilken eski yayınları kendiliğinden tarar." · `bosta` "Açık · yayıncı yok, birazdan başlar" · `taraniyor` "Taranıyor: <yayıncı> · <VOD başlığı> · parça 3/12 (ses)" · `duraklatildi_canli` "Canlı yayın var, beklemede. Yayın bitince devam eder." · `limit` "Günlük tarama sınırına ulaştı. Yarın devam eder. [Sınırı değiştir]" · `bekliyor_engel` "Kick engeli nedeniyle bekliyor." · `duraklatildi` "Elle durduruldu. [Devam]". İlerleme çubuğu. Altında sayaç `Bugün tarama 120 MB / 3 GB` (`veri.tarama_mb / sinir_mb`; sınır 0 ise "sınırsız"). `[Şimdi tara]` (`tarama_simdi`, canlı yayıncı varken devre dışı: "Canlı yayın varken taranmaz").
- **Canlı kayıt (katlanır, varsayılan KAPALI, uyarı sabit):** `SinirKutusu` turuncu: "Canlı kayıt açıkken yayın baştan sona bilgisayara kaydedilir. Bu çok veri ve disk kullanır (1080p'de saatte yaklaşık 3-4 GB). Varsayılan kapalıdır." Her yayıncı için satır: ad · `Anahtar` · durum rozeti (`Kaydediyor 1 sa 04 dk · 2,3 GB`, `Yeniden bağlanıyor…`, `Bitti`, `Disk dolmak üzere, durdu`). Kalite seçici `En yüksek · 1080p · 720p · 480p · 360p` ("İnternetin yavaşsa 720p öner"). `kurtarildi` durumunda toast + satır: "Yarım kalan kayıt kurtarıldı (4 parça birleştirildi). [Klasörü aç]". Açma onayı: "<Yayıncı> yayına başlayınca kayıt kendiliğinden başlayacak. Açılsın mı?" [Vazgeç] [Aç].
- **Durumlar:** liste yükleniyor `Iskelet` 4 satır ("Yayınlar Kick'ten alınıyor…"); hata/ağ yok → `HataPaneli` "Yayın listesi alınamadı" + neden + önbellek varsa "Son kaydedilen liste (1 saat öncesi) gösteriliyor." + `[Tekrar dene]`; yayıncının eski yayını yok → `BosDurum` "Bu yayıncının Kick'te saklanan eski yayını yok." (yeni yayıncı ekle düğmesi gerekmez); taklit → taklit bandı.
- Servis: `gecmis.api.liste_getir(yayinci, taze)`, `indir_ekle/indir_iptal/indir_liste/indir_sirayi_surdur`, `tarama_durum/bosta_baslat/bosta_durdur/bosta_ayar/tarama_simdi/veri_bugun`, `kayit_ayar/kayit_baslat/kayit_durdur/kayit_durum/kurtar`. Liste çağrıları iş parçacığında.

### v3.5 İlk açılış sihirbazı (F1: `arayuz/ekranlar/sihirbaz.py`)
**Amaç:** İlk açılışta (anahtar yoksa ya da `ilk_kurulum.tamam` false) kullanıcıyı 6 adımda çalışır duruma getirir. QWizard tarzı; 720x520 sabit pencere (800x600'de sığar), sol 200 px adım listesi (✓ biten, ● geçerli), sağ içerik, altta `[Geri]` `[Atla]` `[İleri]`. Her adım atlanabilir ve sonradan Ayarlar'dan açılır; yalnız "Kick anahtarları" çalışması için gereklidir (atlanırsa dinleyici başlamaz ve bu anlatılır).
```
+-----------------+------------------------------------------+
| 1 Hoş geldin    |  Kick anahtarların                       |
| 2 Kick ●        |  Client ID  [____________________]       |
| 3 Bağlantı      |  Client Secret [__________] [göz]        |
| 4 YouTube       |  [Nereden alırım?]                       |
| 5 Modeller      |  [.env dosyasından al]                   |
| 6 Bitti         |  Anahtarlar bilgisayarının anahtar       |
|                 |  deposuna kaydedilir, dosyaya yazılmaz.  |
+-----------------+------------------------------------------+
|                         [Geri]   [İleri]                    |
+-------------------------------------------------------------+
```
1. **Hoş geldin:** "Olay Anı'na hoş geldin" / "Yayıncılarının chat'ini dinler, heyecanlı anları bulur ve kesitlerini hazırlar. Son seçimi her zaman sen yaparsın; hiçbir şey kendiliğinden yüklenmez." Üç ikonlu satır: Dinler · Bulur · Hazırlar. `[Başla]`.
2. **Kick anahtarları:** alanlar Client ID, Client Secret (gizli, göz ikonu). `[Nereden alırım?]` (kick.com geliştirici sayfası + 3 satır yardım). `[.env dosyasından al]` (varsa bulur: "Proje klasöründe .env bulundu. Anahtarlar alınsın mı?" [Hayır] [Evet, al]; başarı "2 anahtar alındı ✓. .env dosyan silinmedi."). Kaydedince doğrulama: `Doğrulanıyor…` → "Anahtarlar çalışıyor ✓" / hata "Kick bu anahtarı kabul etmedi. Kopyalarken boşluk kalmış olabilir. [Tekrar dene]". Not 12 px: "Anahtarlar işletim sisteminin güvenli anahtar deposuna (keyring) kaydedilir."
3. **Bağlantı:** metin "Kick'in chat mesajlarını sana ulaştırması için internette bir adres gerekir." Seçim kartları: **ngrok (önerilen, adres hiç değişmez)** — alan "ngrok anahtarı (isteğe bağlı)", `[Nereden alırım?]`, `[Atla — Cloudflare yedeğini kullan]`; **Cloudflare (yedek)** — "Adres her açılışta değişebilir; değişirse panele yeniden girmen gerekir." Seçilince "Tünel açılıyor…" sonra adım içinde: "Kick panelindeki Webhook adresine şunu yaz:" `KopyalaAlani(https://…ngrok-free.dev/kick/webhook)` + `[Kopyala]` + `[Kick panelini aç]`; onay `Anahtar`/düğme `[Yazdım, devam et]`. Hata "Adres açılamadı: <neden>. [Tekrar dene] [Cloudflare yedeğini kullan]".
4. **YouTube (isteğe bağlı):** "YouTube kanalına bağlanırsan kanal bilgilerini görür, hazırladığın videoları kendin seçerek yükleyebilirsin. Bağlamasan da program tam çalışır." `[Google dosyasını seç]` → `[YouTube'u bağla]` (v3.3 ile aynı) ; `[Atla]` (vurgulu). Not: "Hiçbir şey kendiliğinden yüklenmez."
5. **Modeller:** üç satır `Anahtar` + boyut: "Konuşma tanıma (Whisper) · ~1,6 GB", "Yapay zekâ yorumcusu (Gemma) · ~2,5 GB", "Görüntü anlama · ~0,85 GB"; toplam "Toplam ~5 GB. İnternetin yavaşsa gece indirmek isteyebilirsin." `[Şimdi indir]` (ilerleme çubuğu, `[Duraklat]`) · `[Sonra indir]` (varsayılan; "Modeller olmadan puanlama yalnız ses ve chat sinyaliyle yapılır."). Boyutlar `modeller.durum()`'dan okunur; metindeki sayılar örnektir, koddan gelen değer yazılır.
6. **Bitti:** "Hazırsın" + özet satırları ✓/○ (Kick anahtarları ✓, Bağlantı ✓ ngrok sabit, YouTube ○ sonra, Modeller ○ sonra) ve `[Dinlemeyi Başlat]` (birincil) `[Ana Ekrana git]`.
- Durumlar: ağ yok → her adımda "İnternet bağlantısı yok. Bağlantıyı kontrol edip tekrar dene." + `[Tekrar dene]` + `[Atla]`; sihirbaz yarıda kapatılırsa bir sonraki açılışta kaldığı adımdan sürer ("Kurulumu tamamlamak ister misin?" [Sonra] [Devam]). Taklit modda adımlar sahte yanıt verir, üstte taklit bandı.
- Servis: `sistem.gizli_kaydet`, `python -m olayani.sistem --gizli-tasi` (.env içe aktar), `tunel_saglayici.ngrok_anahtari_kaydet/ngrok_indir/sec`, `servis.baglanti_durumu()` (adres, sağlayıcı, sabit), `kimlik.*`, `modeller.durum()/indir`.

### v3.6 Ayarlar v3 (F2: `arayuz/ekranlar/ayarlar.py` + `ayarlar_v3.py`)
Mevcut bölümler korunur (Yayıncılar, Tespit, Görseller, Bildirimler, Klasörler, Başlangıç, Kesit, Önizleme). Soldaki bölüm listesi XS'de üstte açılır listeye döner. Eklenenler:
- **Bağlantı:** satırlar (salt okunur, `AyarSatiri`): Sağlayıcı "ngrok (sabit adres)" / "Cloudflare (değişken adres)"; Webhook adresi `KopyalaAlani`; Adres durumu `Rozet` "Sabit, değişmez" / "Her açılışta değişebilir"; Proxy "Otomatik: doğrudan bağlantı" / "Otomatik: proxy 10.x.x.x:1080 algılandı" (`ag.py` seçimi) + `[Yeniden algıla]`; Kick aboneliği "Aktif · 4 yayıncı" / "Eksik: 1 yayıncı, yenileniyor" (`abonelik.durum_oku`); ngrok anahtarı `[Gir / Değiştir]` (alan + "Anahtar güvenli depoya kaydedilir"); `[Bağlantıyı test et]` (tünel + Kick; sonuç "Mesajlar geliyor ✓"). **Chat boşlukları** listesi (`bosluk.oku`): satır "Elraenn · 21:14–21:19 · tünel değişti · ~5 dk" (en çok 20, "Daha fazlası ▾"), üstünde açıklama "Bağlantı kesildiğinde o aralıkta gelen mesajlar kaydedilemeyebilir. Bu aralıklar olay bulmada dikkate alınır." Boşsa `BosDurum` "Hiç chat boşluğu yok. Bağlantı kesilirse burada görürsün." (ikon `check-circle-2`).
- **YouTube:** `Anahtar` "Yeni yüklemeler Gizli başlasın" (KİLİTLİ açık, devre dışı, ipucu "Güvenlik için değiştirilemez; her videoda tek tek seçebilirsin"); Teşekkür şablonları (çok satırlı liste, `[Ekle]` `[Sil]`, her biri düzenlenir, alt not "Program her videoda farklı olanı seçer; yapay zekâ kapalıysa bu şablonlar kullanılır. 'Resmi', 'onaylı', 'iş birliği' gibi ifadeler engellenir."); Açıklama sonu metni (kanalın hayran/kesit kanalı olduğu cümlesi, düzenlenebilir ama boş bırakılırsa uyarı); Yayıncı linkleri tablosu (yayıncı · Kick (otomatik) · Instagram · X · YouTube · `[Kaydet]`); bağlantı durumu + `[Bağlantıyı kes]`.
- **Geçmiş:** Günlük tarama sınırı (sayı girişi MB/GB, 0 = sınırsız, varsayılan 3 GB; "Aşılırsa tarama o gün durur"); Boşta tarama `Anahtar`; Taranacak gün sayısı (varsayılan 3); Saatte en çok indirme (20); Her yayıncıda en iyi kaç an (5-10).
- **Kayıt:** Canlı kayıt kalitesi (`En yüksek · 1080p · 720p · 480p · 360p`), Disk boş yeri uyarı eşiği (5 GB, salt gösterilir), Yayıncı başına anahtarlar (Geçmiş ekranındakiyle aynı bileşen; tek kaynak `kayit_ayar`).
- **Oto edit:** `Anahtar` "Her kesit için otomatik hazırla" (varsayılan KAPALI; açıklama "Açarsan kesit inince arka planda düşük öncelikle edit de hazırlanır. Bilgisayarı yavaşlatabilir."); varsayılan seçenekler (Altyazı, Yakınlaştırma, Boşlukları kes, Chat yorumları, hepsi açık); "Kanca süresi" 1-2 sn.
- **Modeller:** durum listesi (Whisper, Gemma, Görüntü): ✓ yüklü / `[İndir]`, boyut, `[Sil]` (onay). 
- **Hakkında** (v3.7) son bölüm.
- Her bölüm başlığı altında 1 cümle açıklama; kaydet düğmesi yok, değişiklik anında kaydedilir (toast "Kaydedildi ✓"); hatalı değer satır altında bordo 12 px cümle. Yükleniyor/hata/boş: §9 kuralları + yukarıdaki boş metinler.

### v3.7 Hakkında (F2: `arayuz/ekranlar/hakkinda.py`)
```
+------------------------------------------------------+
| [simge 64]  Olay Anı                       v0.1.0   |
| Yayıncıların en heyecanlı anlarını bulur, kesit ve   |
| rapor hazırlar. Son seçim her zaman senin.           |
| Lisans: MIT   [Lisans metnini aç]                    |
| (heart) TEŞEKKÜRLER                                  |
| cumakaya0000 — "kick" projesi (Apache-2.0) kayıt     |
| motoru ve YouTube yükleyici mantığına ilham verdi.   |
|   [github.com/cumakaya0000/kick'i aç]                |
| ÜÇÜNCÜ TARAF LİSANSLAR   [THIRD_PARTY_NOTICES.md'yi aç]|
| Sorun bildirmek için:  [Kayıt dosyalarını klasörde aç]|
+------------------------------------------------------+
```
Tek sütun, en çok 640 px, ortalı; 800x600'de kaydırmasız sığar. Düğmeler dosyayı varsayılan uygulamayla açar (`sistem.ac`); dosya bulunamazsa toast "Lisans dosyası bulunamadı. Programı yeniden kurmayı dene." Bağlantı tarayıcıda açılır (ağ yoksa tarayıcının hatası). Apache-2.0 atıf cümlesi değiştirilmez: "Bu program, Apache-2.0 lisanslı `cumakaya0000/kick` projesinden uyarlanan mantık içerir."

### v3.8 Üst çubuk ve uyarı bandı v3 (F1: üst çubuk; bant F2, sahibi aynı: F2'nin `UyariBandi`)
- **Bağlantı çipi** (Tünel çipinin yerine): `● Bağlantı · ngrok (sabit)` yeşil nokta; `◐ Bağlantı · Cloudflare (değişken)` turuncu; `◔ Bağlantı · açılıyor…` mavi; `✕ Bağlantı · kapalı` bordo. Açılır panel: sağlayıcı, adres `KopyalaAlani`, "Adres: sabit/değişken", son sağlık testi, abonelik durumu ("Kick aboneliği: aktif"), [Bağlantıyı test et], [Ayarlar → Bağlantı]. XS'de yalnız nokta + `Bağlantı`.
- **Kırmızı bant (kapatılamaz, §3.3 stili):** yalnız adres değişip Kick paneline girilmemişse: "Bağlantı adresi değişti. Kick geliştirici panelinde Webhook adresini şuna güncelle:" + `KopyalaAlani(<adres>)` + `[Kopyala]` `[Kick panelini aç]` `[Güncelledim]`. Başlık metni kısaca "panelde güncelle: <adres>" (ElideMiddle). ngrok sabit adreste çıkmaz. Adres düzelmeden "Güncelledim" tıklanırsa test eder; olmazsa "Henüz mesaj gelmiyor. Adresi doğru yazdığından emin ol." 
- **Veri çipi (§17.4 yerine):** `Bugün önizleme 36 MB · tarama 120 MB` tek çip; XS'de `36 / 120 MB`, ipucu iki değer ve sınırlar ("Önizleme sınırı: yok · Tarama sınırı: 3 GB"). Sınıra yaklaşınca (≥%80) turuncu, dolunca bordo: "Tarama sınırı doldu". Tıklanınca Ayarlar → Önizleme/Geçmiş.
- Çip sırası: Dinleyici · Bağlantı · Kick · Kesit · Veri · İstatistik · Zil. L'de hepsi; XS'de en sağdan `ellipsis` menüsüne girer (Veri, İstatistik, Kick önce).

### v3.9 Dosya bölüşümü (çakışmasız; iki frontend paralel)
| Ajan | Yalnız bu dosyaları yazar |
|---|---|
| **frontend-1** | `arayuz/pencere.py` (ana pencere, menü 5 öğe, `gezin`, sekme ekleme — **yalnız frontend-1**), `arayuz/ekranlar/ana_ekran.py`, `yayinci_detay.py`, `gecmis.py`, `gecmis_aralik.py`, `sihirbaz.py`, `arayuz/ortak/v3_bilesenler.py` (PuanRozeti, ZamanCubugu, KuyrukSatiri, SinirKutusu, SahteVeriBandi, HesapYokKarti), üst çubuk (`pencere.py` içinde / `ortak/ustcubuk.py`), `arayuz/depo_gecmis.py` (Geçmiş + sihirbaz servis çağrıları), `arayuz/ortak/tema.py`, `bicim.py` |
| **frontend-2** | `ekranlar/olaylar.py`, `olay_detay.py`, `olay_detay_v3.py`, `oto_edit_bolumu.py`, `yuz_kutusu_diyalogu.py`, `youtube.py`, `youtube_kuyruk.py`, `youtube_duzenleyici.py`, `ayarlar.py`, `ayarlar_v3.py`, `hakkinda.py`, `bant.py` (uyarı bandı v3), `bildirim.py`, `arayuz/depo_f2.py`, `arayuz/depo_youtube.py` |
- **Ortak bileşen sırası:** F1 ilk işi `v3_bilesenler.py`'yi yazıp commit etmek (F2 dosya hazır olana dek kendi ekran dosyasında geçici yerel sınıf kullanır, F1 commit edince silip içe aktarır). F2'nin `Onay`, `BosDurum`, `Iskelet`, `HataPaneli`, `KopyalaAlani`, `Anahtar`, `Toast` bileşenleri F2'nindir; F1 bunları yalnız içe aktarır (değiştirmez). `tema.py` değişikliği isteği F1'e gider.
- **Sekme ekleme:** YouTube sekmesinin ve Hakkında bağlantısının `pencere.py`'ye kaydı F1 yapar: `ekranlar.youtube.YouTubeEkrani` ve `ekranlar.hakkinda.HakkindaEkrani` sınıf adlarına göre tembel içe aktarır (dosya yoksa "Bu ekran hazırlanıyor" `BosDurum`). F2 sınıf adlarını bu belgedeki adlarla verir. F1'in v3.8 üst çubuğu F2'nin `UyariBandi` sınıfını kullanır.
- **Test:** testci-2 `tests/test_arayuz_v3_*.py` (offscreen, taklit modlar, 800x600 + 1920x1080 ekran görüntüleri `docs/denetim/`); gerçek `output/` kopyalanmaz.
- **Kabul:** her ekran 800x600 ve 1920x1080'de kesilmeden açılır, "Veri yok" yazısı hiçbir yerde geçmez (`grep -ri "veri yok" arayuz/` boş), taklit/hesapsız/hatalı/yükleniyor durumları denetçi tarafından ekran görüntüsüyle onaylanır.
