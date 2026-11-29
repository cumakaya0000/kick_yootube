"""Servis adaptörü + periyodik yoklama + sinyaller. Ekranlar servisi DOĞRUDAN çağırmaz; depo'dan okur, depo'ya komut verir.
Sağlayıcı: gerçek `olayani.servis` (varsayılan) ya da `taklit.TaklitServis` (OLAYANI_TAKLIT=1 / --taklit; sadece geliştirme).
Servis çağrılarının hepsi arka plan işçisinde yapılır; sonuçlar sinyalle gelir (arayüz donmaz)."""
import os
import time
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal

from .ortak.calisanlar import arka_plan, hata_metni
from .ortak import bicim

TAKLIT_ENV = "OLAYANI_TAKLIT"

def saglayici_sec(taklit=None):
    """(servis_modulu, taklit_mi). Gerçek servis içe aktarılamazsa taklite düşer ve bunu bildirir."""
    taklit = taklit if taklit is not None else os.environ.get(TAKLIT_ENV, "") not in ("", "0")
    if not taklit:
        try:
            from olayani import servis
            return servis, False
        except Exception as e:     # noqa
            print("UYARI: gerçek servis yüklenemedi, taklit veri kullanılıyor:", e)
    from .taklit import TaklitServis
    return TaklitServis(), True


class Depo(QObject):
    # --- sinyaller (F2 de bağlanır)
    durum_degisti = Signal(object)            # DinleyiciDurumu
    istatistik_degisti = Signal(object)       # Istatistik
    yayin_degisti = Signal(object)            # {slug: YayinBilgisi}
    olaylar_degisti = Signal(list)            # list[Olay], yeni -> eski (son 2-3 gün)
    yeni_bildirim = Signal(object)            # servis.Bildirim (olay akışından, canlı)
    yeni_olay = Signal(object)                # Bildirim tur=olay
    bildirimler_degisti = Signal(list)        # son 50, yeni -> eski
    yayincilar_degisti = Signal(list)         # [slug]
    baglanti_sorunu = Signal(str)             # servis okunamadı (Türkçe mesaj)
    islem_bitti = Signal(str, bool, str)      # (ad, basarili, mesaj): "baslat" | "durdur" | "tunel" ...
    chat_ilk = Signal(str, list)              # (slug, list[ChatMesaj]) ilk 300
    chat_yeni = Signal(str, list)             # (slug, yeni mesajlar)

    def __init__(self, sv=None, taklit=None, parent=None):
        super().__init__(parent)
        if sv is None:
            sv, taklit = saglayici_sec(taklit)
        self.sv = sv; self.taklit = bool(taklit)
        self.durum = None; self.ist = None; self.yayin = {}; self.olaylar = []; self.bildirimler = []
        self.yayincilar = []; self.ilk_durum = False; self.ilk_ist = False
        self._ucta = set(); self._akis_konum = 0; self._akis_ilk = True
        self.islemde = {}                    # "baslat": True ...
        self._chat_ad = None; self._chat_imlec = None
        self._son_yayin_yenile = 0.0; self._son_sorun = None
        self.t_durum = QTimer(self); self.t_durum.timeout.connect(self._durum_yokla); self.t_durum.setInterval(2500)
        self.t_ist = QTimer(self); self.t_ist.timeout.connect(self._ist_yokla); self.t_ist.setInterval(6000)
        self.t_olay = QTimer(self); self.t_olay.timeout.connect(self._olay_yokla); self.t_olay.setInterval(8000)
        self.t_chat = QTimer(self); self.t_chat.timeout.connect(self._chat_yokla); self.t_chat.setInterval(1000)
        self.t_akis = QTimer(self); self.t_akis.timeout.connect(self._akis_yokla); self.t_akis.setInterval(2000)

    # ------------------------------------------------------------ yaşam
    def baslat_yoklama(self):
        self._yayincilari_oku()
        # Yayın canlılık durumu dinleyici yanıtından bağımsız yenilensin.
        # Dinleyici kapalı/yavaş olsa bile ana ekrandaki kartlar güncel kalır.
        self._yayin_yenile(zorla=True)
        for f in (self._durum_yokla, self._ist_yokla, self._olay_yokla, self._akis_yokla, self._bildirim_oku):
            f()
        for t in (self.t_durum, self.t_ist, self.t_olay, self.t_akis): t.start()

    def durdur_yoklama(self):
        for t in (self.t_durum, self.t_ist, self.t_olay, self.t_chat, self.t_akis): t.stop()

    def yenile(self):
        for f in (self._durum_yokla, self._ist_yokla, self._olay_yokla): f()
        self._yayin_yenile(zorla=True)

    def yayinci_listesi_yenile(self):
        """Ayarlar'dan yayıncı eklendi/çıkarıldı: yeni kart ve canlılık bilgisini hemen yükle."""
        self._yayincilari_oku()
        self._ist_yokla()
        self._durum_yokla()
        yenile = getattr(self.sv, "yayin_bilgisi_yenile", None)
        if yenile:
            def taze():
                try: return yenile(en_az_aralik_sn=0)
                except TypeError: return yenile()
            self._son_yayin_yenile = time.time()
            self._is("yayin-yeni", taze, self._yayin_geldi)

    def _is(self, anahtar, fn, ok, *a):
        """Aynı anahtarlı işi üst üste bindirmez."""
        if anahtar in self._ucta: return
        self._ucta.add(anahtar)
        def bitti(r, ok=ok):
            self._ucta.discard(anahtar); ok(r)
        def hata(e):
            self._ucta.discard(anahtar); self._sorun(e)
        arka_plan(fn, *a, ok=bitti, hata=hata)

    def _sorun(self, e):
        m = hata_metni(e)
        if m != self._son_sorun:
            self._son_sorun = m; self.baglanti_sorunu.emit(m)

    # ------------------------------------------------------------ yoklamalar
    def _yayincilari_oku(self):
        try:
            l = [str(x).lower() for x in self.sv.ayarlari_oku().yayincilar]
        except Exception as e:     # noqa
            self._sorun(e); return
        if l != self.yayincilar:
            self.yayincilar = l; self.yayincilar_degisti.emit(l)

    def _durum_yokla(self):
        self._is("durum", self.sv.durum_oku, self._durum_geldi)
    def _durum_geldi(self, d):
        self._son_sorun = None; self.durum = d; self.ilk_durum = True; self.durum_degisti.emit(d)
        self._yayin_yenile()

    def _ist_yokla(self):
        f = getattr(self.sv, "istatistik_oku", None)
        if f: self._is("ist", f, self._ist_geldi)
    def _ist_geldi(self, i):
        self.ist = i; self.ilk_ist = True
        self._yayincilari_birlestir(i); self.istatistik_degisti.emit(i)

    def _yayincilari_birlestir(self, i):
        sira = [y.ad for y in i.yayincilar]
        if sira and sira != self.yayincilar and set(sira) >= set(self.yayincilar):
            self.yayincilar = sira; self.yayincilar_degisti.emit(sira)

    def _yayin_yenile(self, zorla=False):
        """Küçük resim/başlık: dosyadan okur; 60 sn'de bir Kick'ten yeniler (ağ → işçi)."""
        simdi = time.time()
        def yap():
            if zorla or simdi - self._son_yayin_yenile > 60:
                self._son_yayin_yenile = simdi
                f = getattr(self.sv, "yayin_bilgisi_yenile", None)
                if f:
                    try: return f()
                    except Exception: pass     # noqa — ağ yoksa dosyadakiyle devam
            return self.sv.yayin_bilgisi_oku()
        self._is("yayin", yap, self._yayin_geldi)
    def _yayin_geldi(self, b):
        self.yayin = b or {}; self.yayin_degisti.emit(self.yayin)

    def _olay_yokla(self):
        def yap():
            sonuc = []; gunler = self.sv.gunleri_listele()[:3]
            for g in gunler:
                sonuc += sorted(self.sv.olaylari_getir(g), key=lambda o: o.an, reverse=True)
            return sonuc
        self._is("olay", yap, self._olay_geldi)
    def _olay_geldi(self, l):
        if [(o.tarih, o.no, o.etiket, o.kesit_var) for o in l] != [(o.tarih, o.no, o.etiket, o.kesit_var) for o in self.olaylar]:
            self.olaylar = l; self.olaylar_degisti.emit(l)

    def _bildirim_oku(self):
        f = getattr(self.sv, "bildirim_akisi", None)
        if f: self._is("bildirim", f, self._bildirim_geldi)
    def _bildirim_geldi(self, l):
        self.bildirimler = l or []; self.bildirimler_degisti.emit(self.bildirimler)

    def _akis_yokla(self):
        def yap():
            return self.sv.olay_akisi_oku(self._akis_konum)
        def ok(r):
            kayit, konum = r; self._akis_konum = konum
            ilk, self._akis_ilk = self._akis_ilk, False
            if ilk or not kayit: return
            from olayani.servis import Bildirim
            for k in kayit:
                b = Bildirim(zaman=k.get("zaman", time.time()), tur=k.get("tur", "uyari"), metin=k.get("metin", ""), olay_no=k.get("olay_no"), ham=k)
                self.yeni_bildirim.emit(b)
                if b.tur == "olay": self.yeni_olay.emit(b)
            self._bildirim_oku()
            if any(k.get("tur") in ("olay", "olay_guncelle") for k in kayit): self._olay_yokla()
        self._is("akis", yap, ok)

    # ------------------------------------------------------------ okuma yardımcıları
    def yd(self, ad):
        """Dinleyici durumundaki yayıncı (canlı sayaçlar) ya da None."""
        for y in (self.durum.yayincilar if self.durum else []):
            if y.ad == ad: return y

    def yi(self, ad):
        for y in (self.ist.yayincilar if self.ist else []):
            if y.ad == ad: return y

    def yb(self, ad): return self.yayin.get(ad)

    def canli_mi(self, ad):
        y = self.yd(ad); i = self.yi(ad); b = self.yb(ad)
        return bool((y and y.canli) or (i and i.canli) or (b and b.canli))

    def dinleyici_calisiyor(self):
        return bool(self.durum and self.durum.durum == "calisiyor")

    def olaylar_of(self, ad=None, en_fazla=None):
        l = [o for o in self.olaylar if ad is None or o.yayinci == ad]
        return l[:en_fazla] if en_fazla else l

    def olay_bul(self, tarih, no):
        for o in self.olaylar:
            if o.tarih == tarih and int(o.no) == int(no): return o

    def bugun_olaylar(self):
        bugun = self.sv.bugun() if hasattr(self.sv, "bugun") else time.strftime("%Y-%m-%d")
        return [o for o in self.olaylar if o.tarih == bugun]

    def mesaj_dk(self, ad):
        """Güncel msj/dk: canlı sayaç (dinleyici açıkken) yoksa diskten son 60 sn."""
        y = self.yd(ad)
        if y and y.canli and self.dinleyici_calisiyor(): return int(y.son_dk_mesaj or 0)
        i = self.yi(ad)
        return int(i.son_dk_mesaj or 0) if i else 0

    def toplam_mesaj_dk(self):
        return int(self.ist.genel.dakika_toplam_mesaj) if self.ist else sum(self.mesaj_dk(a) for a in self.yayincilar)

    def hiz_serisi(self, ad, aralik="2sa"):
        """-> (zamanlar[unix], msj_dk[], normal_msj_dk). aralik: '30dk' | '2sa' | 'bugun'. Diskten, her zaman dolu.
        Servis kovaları sayıdır; burada msj/dk'ya çevrilir."""
        i = self.yi(ad); simdi = time.time()
        if not i: return [], [], 0.0
        if aralik == "30dk": say, kova, bas = i.hiz_30dk, 30, simdi // 30 * 30 - 59 * 30
        elif aralik == "2sa": say, kova, bas = i.hiz_2sa, 120, simdi // 120 * 120 - 59 * 120
        else: say, kova, bas = i.hiz_bugun, 600, i.hiz_bugun_baslangic
        if aralik == "son":       # son yayın etkinliği: bugünkü serinin dolu kısmı + %5 pay
            say = list(say or []); nz = [k for k, x in enumerate(say) if x > 0]
            if nz:
                pay = max(2, int(0.05 * (nz[-1] - nz[0] + 1))); a = max(0, nz[0] - pay); b = min(len(say), nz[-1] + pay + 1)
                say, bas = say[a:b], bas + a * kova
        v = [x * 60.0 / kova for x in (say or [])]
        z = [bas + k * kova + kova / 2 for k in range(len(v))]
        if aralik == "bugun" and v: z, v = z[:], v   # son kova henüz dolmadı; yine de gösterilir
        return z, v, self.normal_dk(ad, v)

    def normal_dk(self, ad, seri=None):
        y = self.yd(ad)
        if y and y.normal_hiz: return float(y.normal_hiz) * 60
        v = sorted(x for x in (seri or []) if x > 0)
        return float(v[len(v) // 2]) if v else 0.0

    def saatlik(self, ad):
        """Bugün saat saat toplam mesaj (24 değer)."""
        i = self.yi(ad)
        return [int(x) for x in (i.hiz_bugun_saatlik if i else [0] * 24)]

    def yayin_araliklari(self, ad):
        i = self.yi(ad); return [tuple(a) for a in (i.yayin_araliklari if i else [])]

    # ------------------------------------------------------------ komutlar (hepsi arka planda)
    def _komut(self, ad, fn, basari="", *a):
        if self.islemde.get(ad): return
        self.islemde[ad] = True
        def ok(r):
            self.islemde[ad] = False; self.islem_bitti.emit(ad, True, basari); self._durum_yokla()
        def hata(e):
            self.islemde[ad] = False; self.islem_bitti.emit(ad, False, hata_metni(e)); self._durum_yokla()
        arka_plan(fn, *a, ok=ok, hata=hata)

    def dinlemeyi_baslat(self): self._komut("baslat", self.sv.baslat, "Dinleyici başlatıldı.")
    def dinlemeyi_durdur(self): self._komut("durdur", self.sv.durdur, "Dinleyici durduruldu.")
    def tekrar_dene(self): self._komut("baslat", self.sv.yeniden_dene, "Dinleyici yeniden başlatıldı.")
    def tunel_yeniden_ac(self): self._komut("tunel", self.sv.tunel_yeniden_ac, "Tünel yeniden açılıyor.")

    def kick_url(self, ad):
        try: return self.sv.kick_url(ad)
        except Exception: return f"https://kick.com/{ad}" if self.canli_mi(ad) else f"https://kick.com/{ad}/videos"

    # ------------------------------------------------------------ canlı chat (Yayıncı Detay)
    def chat_izle(self, ad):
        """Yayıncı Detay açılınca çağır. İlk 300 mesaj `chat_ilk`, sonra 1 sn'de bir `chat_yeni` gelir."""
        self._chat_ad = ad; self._chat_imlec = None; self.t_chat.start()
        def ok(sayfa):
            if self._chat_ad != ad: return
            self._chat_imlec = sayfa.imlec; self.chat_ilk.emit(ad, list(sayfa.mesajlar))
        def hata(e):
            self._sorun(e); self.chat_ilk.emit(ad, [])
        arka_plan(lambda: self.sv.chat_akisi(ad, 300), ok=ok, hata=hata)

    def chat_birak(self):
        self._chat_ad = None; self.t_chat.stop()

    def _chat_yokla(self):
        ad, im = self._chat_ad, self._chat_imlec
        if not ad or im is None: return
        def yap(): return self.sv.chat_yeni(ad, im)
        def ok(s):
            if self._chat_ad != ad: return
            self._chat_imlec = s.imlec
            if s.mesajlar: self.chat_yeni.emit(ad, list(s.mesajlar))
        self._is("chat", yap, ok)
