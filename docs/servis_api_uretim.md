# Üretim ve indirme izleyici API'si (backend-2)

Hepsi Python fonksiyonu; istisna fırlatmaz (hatalar dönen dict'te ve `logs/uretim.log`'da). `OLAYANI_KOK` ortam değişkeni köküdür.

## olayani.uretim
### `olay_klasorunu_doldur(klasor: Path) -> dict`
`meta.json` + chat kaydından üretir: `chat_tam.pdf`, `en_cok_yazilanlar.pdf`, `yorumlar/01..08.png`, `kesit_bekliyor.txt`, `uretim_durumu.json`.
Idempotent; yorumlar zaten varsa korunur (yeniden seçim yalnız `yorumlari_yeniden_sec`). Tipik süre 0,5-2 sn. Dönüş:
```
{"klasor": str, "hata": str|None,            # hata: meta/chat okunamadı gibi genel hata; None = genel sorun yok
 "sure_sn": float,
 "ciktilar": {"chat_tam.pdf": {"durum": "tamam"|"hata"|"atlandi", "yol": str|None, "hata": str|None, "zaman": iso, "sure_sn": float},
              "en_cok_yazilanlar.pdf": {...}, "yorumlar": {... "yol": klasör}, "kesit_bekliyor.txt": {...}},
 "yorumlar": [ {"dosya": "01.png", "mesaj": str, "nick": gerçek, "gorunen_nick": "k***23", "nick_maskeli": bool,
                "grup": str, "grup_adedi": int, "saat": "HH:MM:SS"} ... ]}
```
### `yorumlari_yeniden_sec(klasor: Path) -> list[Path]`
Eski PNG'leri siler, farklı bir seçimle 7-8 yeni üretir; `uretim_durumu.json` güncellenir. Hata olursa `[]`.

### `uretim_durumu.json` (olay klasöründe; arayüz bunu okuyabilir)
`{"surum":1, "guncelleme": iso, "sure_sn": float, "pencere": {"baslangic","bitis","once_sn","sonra_sn","mesaj_sayisi","hassas_mesaj_sayisi"}, "ciktilar": {yukarıdaki gibi}, "yorumlar": [yukarıdaki gibi]}`
### Yardımcılar
- `olayani.uretim.hassas.hassas_mi(metin) -> {"kufur": bool, "kisisel": bool}`; `isaretler(metin) -> ["küfür","telefon",...]`. Listeler/regex aynı dosyada genişletilebilir.
- `olayani.uretim.grup.nick_maskele("kullanici23") -> "k***23"` (<=3 karakter: "k***").
- `olayani.uretim.nick_maske_acik() -> bool` (config `gorsel.nick_maske`, yoksa True).
- Komut satırı: `uret.py <klasor>`, `uret.py --hepsi [--zorla]`, `uret.py <klasor> --yorumlari-yeniden-sec`.

### Önerilen config anahtarları (config.yaml'a yazılmadı; yoksa varsayılan geçerli)
```
gorsel:  { nick_maske: true }            # yorum PNG'lerinde nick maskeli (varsayılan true)
uretim:  { pencere_genisletme_sn: 0 }     # PDF penceresi için once_sn/sonra_sn'ye eklenir
indirme: { klasorler: [] }                # boşsa: xdg DOWNLOAD, ~/Downloads, ~/İndirilenler
```
Not: yorum seçimi sadece en çok yazılan 15 gruptan, küfür/kişisel bilgi içermeyen mesajlardan; ayrıca `kesit_bekliyor.txt` içinde medya ajanı için
`Önerilen kesit başlangıç: HH:MM:SS (VOD S:DD:ss)` ve `Önerilen kesit bitiş: ...` satırları vardır.

## olayani.indirme
```
IndirmeIzleyici(klasorler=None, durum_dosyasi=None, cikti=None, max_yas_sn=259200, dogrula="hizli"|"tam"|None)
  .tara() -> list[KlipAdayi]     # tamamlanmış (boyutu değişmeyen, .part/.crdownload'suz), olayla eşleşen, daha önce sorulmamış dosyalar
  .isaretle(dosya, karar)   # karar "kabul" | "red"; data/durum/indirme_izleyici.json'a yazar, bir daha sorulmaz
  .sorulmus_mu(dosya) -> bool
  .dongu(geri_cagri, durdur: threading.Event=None, aralik_sn=5)   # bloklayan; iş parçacığında çalıştır
izleyici_baslat(geri_cagri, klasorler=None) -> (IndirmeIzleyici, durdur_olayi)   # arka plan iş parçacığı
varsayilan_klasorler() -> list[Path]
KlipAdayi: {dosya: str, boyut: int, zaman: iso (dosya değişim zamanı), adaylar: [Aday]}   .sozluk() -> dict
Aday: {olay_klasoru: str, no: int, yayinci: str, kick_saati: iso, fark_dk: float, kesit_var: bool}
```
Eşleşme: dosya zamanı olaydan SONRAKİ 30 dk içinde; sıralama: kesit.mp4'ü olmayanlar önce, sonra en yakın. Eşleşmeyen dosya hiç döndürülmez.
Dosya TAŞINMAZ (taşıma `servis.kesit_ekle`de). Doğrulama `olayani.medya` yoksa atlanır; "hizli" = ffprobe, "tam" = `mp4_mu_gecerli` (tam çözme, yavaş).
