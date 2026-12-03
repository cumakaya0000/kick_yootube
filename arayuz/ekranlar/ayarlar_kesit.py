"""Ayarlar → Kesit bölümü (tasarım §16.6). `AyarlarSayfasi` bu mixin'i kalıtır (ayarlar.py).

Alanlar (self.alanlar anahtarları): kesit.acik · kesit.yayincilar ({ad: bool}) · kesit.on_pay_sn · kesit.son_pay_sn · kesit.sure ((en az, en çok)) · kesit.genis ((önce, sonra)) · kesit.isaret_esigi ·
kesit.kalite ("en_yuksek|1080|720") · kesit.saatlik_sinir · kesit.hiz_siniri_kbps (0 = sınırsız) · kesit.izleyici_klipleri.
Kaydet: arayuz.kesit_depo.kesit_ayarlari_kaydet (servis → config.yaml `kesit:`). Doğrulama: kesit_depo.kesit_ayar_dogrula.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QGraphicsOpacityEffect, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget, QFrame)

from arayuz import depo_f2 as D
from arayuz import kesit_depo as KD
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Segment
from arayuz.ortak.bilesenler2 import (Anahtar, AyarBolumu, Dugme, HataPaneli, KisaEtiket, Onay, avatar_pixmap, dugme_kilitle, etiket,
                                      ikon_dugme, temizle)
from arayuz.ortak.ikon import piksel
from arayuz.ortak.kesit import boyut_metni

KALITE = [("en_yuksek", "En yüksek"), ("1080", "1080p"), ("720", "720p")]
ESKI_SILME_GUN = 30


def _spin(en_az, en_cok, deger=0, genislik=72):
    s = QSpinBox()
    s.setRange(en_az, en_cok)
    s.setValue(deger)
    s.setFixedWidth(genislik)
    s.setMinimumHeight(36)
    return s


def _kucuk(metin, renk=None):
    l = QLabel(metin)
    l.setStyleSheet(f"{T.tip_qss('kucuk')} color:{renk or T.YAZI2}; background:transparent;")
    return l


class SayiKontrol(QWidget):
    """Bir ya da birkaç sayı kutusu + birim + varsayılana dön. alanlar = [(etiket|"", (en_az, en_cok), varsayılan), ...].
    deger(): tek alanda int, çoklu alanda tuple. `toplam=True` ise "Toplam N sn" gösterir."""
    degisti = Signal()

    def __init__(self, alanlar, ad, birim="sn", toplam=False):
        super().__init__()
        self._tek = len(alanlar) == 1
        self.varsayilan = tuple(a[2] for a in alanlar)
        self._toplam_var = toplam
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.spinler = []
        for et, (lo, hi), v in alanlar:
            sp = _spin(lo, hi, v)
            sp.setAccessibleName(f"{ad}: {et}".rstrip(": ") + f" ({birim})")
            if et:
                h.addWidget(_kucuk(et))
            h.addWidget(sp)
            h.addWidget(_kucuk(birim))
            h.addSpacing(6)
            sp.valueChanged.connect(self._yaz)
            self.spinler.append(sp)
        self.toplam = QLabel()
        self.toplam.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        self.toplam.setMinimumWidth(self.fontMetrics().horizontalAdvance("Toplam 999 sn") + 4)
        self.toplam.setVisible(toplam)
        h.addWidget(self.toplam)
        self.sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön", "hayalet", 36)
        self.sifirla.clicked.connect(lambda: self.ata(self.varsayilan[0] if self._tek else self.varsayilan))
        h.addWidget(self.sifirla)
        self._yaz()

    def deger(self):
        v = tuple(sp.value() for sp in self.spinler)
        return v[0] if self._tek else v

    def ata(self, v):
        v = (v,) if self._tek else tuple(v)
        for sp, x in zip(self.spinler, v):
            sp.setValue(int(x))

    def _yaz(self, *_):
        if self._toplam_var:
            self.toplam.setText(f"Toplam {sum(sp.value() for sp in self.spinler)} sn")
        self.sifirla.setVisible(tuple(sp.value() for sp in self.spinler) != self.varsayilan)
        self.degisti.emit()


class HizKontrol(QWidget):
    """[Sınırsız | Sınırlı]  [800] KB/sn"""
    degisti = Signal()

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.seg = Segment(["Sınırsız", "Sınırlı"], 0)
        self.sp = _spin(100, 5000, 800, 88)
        self.sp.setAccessibleName("İndirme hızı sınırı (KB/sn)")
        self.birim = _kucuk("KB/sn")
        h.addWidget(self.seg)
        h.addWidget(self.sp)
        h.addWidget(self.birim)
        self.seg.secildi.connect(lambda _: self._yaz())
        self.sp.valueChanged.connect(lambda _: self._yaz())
        self._yaz()

    def deger(self):
        return int(self.sp.value()) if self.seg.i == 1 else 0

    def ata(self, v):
        v = int(v or 0)
        self.seg.sec(1 if v > 0 else 0, yay=False)
        if v > 0:
            self.sp.setValue(max(100, min(5000, v)))
        self._yaz()

    def _yaz(self):
        sinirli = self.seg.i == 1
        self.sp.setVisible(sinirli)
        self.birim.setVisible(sinirli)
        self.degisti.emit()


class _DiskCubugu(QWidget):
    """8 px yığılı çubuk: kesit sarı · geniş mavi · klip gri · diğer çizgi_guclu · kalan ray."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(8)
        self.d = {}

    def ata(self, d: dict):
        self.d = dict(d)
        self.setToolTip(f"Kesitler {boyut_metni(d.get('kesit_bayt', 0))} · Geniş kesitler {boyut_metni(d.get('genis_bayt', 0))} · "
                        f"Klipler {boyut_metni(d.get('klip_bayt', 0))} · Diğer çıktılar {boyut_metni(d.get('diger_bayt', 0))} · "
                        f"Boş alan {boyut_metni(d.get('bos_bayt', 0))}")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.CIZGI))
        p.drawRoundedRect(QRectF(0, 0, w, 8), 4, 4)
        d = self.d
        parcalar = [("kesit_bayt", T.SARI), ("genis_bayt", T.BILGI), ("klip_bayt", T.YAZI2), ("diger_bayt", T.CIZGI_GUCLU)]
        toplam = sum(d.get(k, 0) for k, _ in parcalar) + d.get("bos_bayt", 0)
        if toplam <= 0:
            return
        p.setClipPath(self._yol(w))
        x = 0.0
        for k, renk in parcalar:
            gen = max(0.0, d.get(k, 0) / toplam * w)
            if d.get(k, 0) and gen < 2:
                gen = 2
            p.setBrush(QColor(renk))
            p.drawRect(QRectF(x, 0, gen, 8))
            x += gen

    def _yol(self, w):
        from PySide6.QtGui import QPainterPath
        y = QPainterPath()
        y.addRoundedRect(QRectF(0, 0, w, 8), 4, 4)
        return y


class KesitAyarMixin:
    # ------------------------------------------------------------ kurulum
    def _kesit_kur(self):
        gl = self.sayfa["kesit"]
        self._kesit_tam: dict = dict(KD.VARSAYILAN_KESIT_AYAR)
        self._oner_veri: dict = {}
        self._oner_deger: dict = {}
        self._kes_yay: dict = {}
        self._kesit_hata_et: dict = {}

        # --- Otomatik kesit
        self.kes_ana = AyarBolumu("Otomatik kesit")
        self.an_kesit = Anahtar()
        self.an_kesit.toggled.connect(self._kontrol)
        s = self.kes_ana.satir("Otomatik kesit", "Olay yakalanınca video kesiti kendiliğinden indirilir. Kapatırsan kesiti elle eklersin.",
                               self.an_kesit)
        self._alan("kesit.acik", self.an_kesit.isChecked, self.an_kesit.setChecked, s)
        gl.addWidget(self.kes_ana)

        # --- Ayrıntılar (kapatınca %40 pasif)
        self.kes_ayrinti = QWidget()
        al = QVBoxLayout(self.kes_ayrinti)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(16)

        self.kes_yay_kart = AyarBolumu("Hangi yayıncılar için",
                                       "Kapattığın yayıncının olaylarında kesit alınmaz. Olaylar yine kaydedilir; kesiti istersen elle alabilirsin.")
        self.kes_yay_liste = QVBoxLayout()
        self.kes_yay_liste.setSpacing(0)
        self.kes_yay_kart.layout_().addLayout(self.kes_yay_liste)
        self.kes_yay_uyari = etiket("Hiçbir yayıncı açık değil; kesit alınmayacak.", "govde", T.UYARI, kelime=True)
        self.kes_yay_uyari.hide()
        self.kes_yay_kart.layout_().addWidget(self.kes_yay_uyari)
        self.kes_yay_kart.layout_().addSpacing(8)
        self._alan("kesit.yayincilar", lambda: {k: a.isChecked() for k, a in self._kes_yay.items()}, self._kes_yay_ata, None)
        al.addWidget(self.kes_yay_kart)

        k = AyarBolumu("Kesit ayarları", "Yeni kesit ayarları bir sonraki olaydan itibaren geçerli (kuyruktaki işlere uygulanmaz).")
        # pencere (CLAUDE.md "KESİT PENCERESİ KARARI")
        self.k_onpay = SayiKontrol([("", (5, 120), 25)], "Başlangıç payı")
        self.k_onpay.degisti.connect(self._kontrol)
        satir = k.satir("Kesit başlangıç payı", "Tepki anından kaç saniye önce başlasın. Chat geç tepki verdiği için önceki kısım önemli.",
                        self.k_onpay)
        self._alan("kesit.on_pay_sn", self.k_onpay.deger, self.k_onpay.ata, satir)
        self._kes_hata("on_pay_sn", k)
        self.k_sonpay = SayiKontrol([("", (0, 60), 5)], "Bitiş payı")
        self.k_sonpay.degisti.connect(self._kontrol)
        satir = k.satir("Kesit bitiş payı", "Chat normale döndüğü an ile tepki anından hangisi daha geçse, ondan kaç saniye sonra bitsin.",
                        self.k_sonpay)
        self._alan("kesit.son_pay_sn", self.k_sonpay.deger, self.k_sonpay.ata, satir)
        self._kes_hata("son_pay_sn", k)
        self.k_sure = SayiKontrol([("En az", (5, 180), 20), ("En çok", (5, 300), 45)], "Kesit süresi")
        self.k_sure.degisti.connect(self._kontrol)
        satir = k.satir("Kesit süresi", "Kesit bu iki süre arasında kalır: çok kısa olaylar uzatılır, çok uzun olaylar kısaltılır.", self.k_sure)
        self._alan("kesit.sure", self.k_sure.deger, self.k_sure.ata, satir)
        self._kes_hata("sure", k)
        self.k_genis = SayiKontrol([("Önce", (5, 180), 60), ("Sonra", (3, 120), 30)], "Geniş kesit", toplam=True)
        self.k_genis.degisti.connect(self._kontrol)
        satir = k.satir("Geniş kesit", "Montajda esneklik için kesitten daha uzun bir kopya: tepki anından önce ve sonra kaç saniye alınır.",
                        self.k_genis)
        self._alan("kesit.genis", self.k_genis.deger, self.k_genis.ata, satir)
        self._kes_hata("genis", k)
        self.k_esik = SayiKontrol([("", (5, 500), 20)], "İşaret eşiği", birim="işaret")
        self.k_esik.degisti.connect(self._kontrol)
        satir = k.satir("İşaret eşiği", "Bir yayıncı için en az bu kadar \"Asıl an burada\" işareti koyunca başlangıç payı önerilir.",
                        self.k_esik)
        self._alan("kesit.isaret_esigi", self.k_esik.deger, self.k_esik.ata, satir)
        self._kes_hata("isaret_esigi", k)
        # kalite
        self.k_kalite = Segment([a for _, a in KALITE], 0)
        self.k_kalite.secildi.connect(lambda _: self._kontrol())
        satir = k.satir("Kalite", "En yüksek: kaynağın en iyi kalitesi (genelde 1080p60). Düşük seçersen dosya küçülür, kalite düşer. "
                                  "En yüksek alınamazsa 2 denemeden sonra bir alt kalite kullanılır; olay detayında belirtilir.",
                        self.k_kalite)
        self._alan("kesit.kalite", lambda: KALITE[self.k_kalite.i][0],
                   lambda v: self.k_kalite.sec(next((i for i, (a, _) in enumerate(KALITE) if a == v), 0), yay=False), satir)
        # saatlik sınır
        self.k_saat = _spin(1, 60, 20)
        self.k_saat.setAccessibleName("Saatlik indirme sınırı")
        self.k_saat.valueChanged.connect(self._kontrol)
        sw = QWidget()
        sh = QHBoxLayout(sw)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(8)
        sh.addWidget(self.k_saat)
        sh.addWidget(_kucuk("indirme / saat"))
        self.k_saat_sinirsiz = etiket("Sınırsız", "govde_k", T.YAZI)
        self.k_saat_sinirsiz.setToolTip("İndirme ve veri sınırları kapalı. Açmak için Ayarlar → Sınırlar.")
        self.k_saat_sinirsiz.hide()
        sh.addWidget(self.k_saat_sinirsiz)
        self.k_saat_sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön", "hayalet", 36)
        self.k_saat_sifirla.clicked.connect(lambda: self.k_saat.setValue(20))
        sh.addWidget(self.k_saat_sifirla)
        satir = k.satir("Saatlik sınır", "Kick'i yormamak için saatte en çok bu kadar indirme yapılır. Yalnız Ayarlar → Sınırlar açıkken uygulanır.", sw)
        self._alan("kesit.saatlik_sinir", self.k_saat.value, self.k_saat.setValue, satir)
        self.k_saat_not = etiket("Yüksek sınır, Kick'in seni engelleme riskini artırır.", "kucuk", T.UYARI, kelime=True)
        self.k_saat_not.hide()
        k.layout_().addWidget(self.k_saat_not)
        self._kes_hata("saatlik_sinir", k)
        # hız
        self.k_hiz = HizKontrol()
        self.k_hiz.degisti.connect(self._kontrol)
        satir = k.satir("İndirme hızı", "İnternetin yavaşsa, chat'i ve diğer işlerini yormaması için hızı sınırlayabilirsin.", self.k_hiz)
        self._alan("kesit.hiz_siniri_kbps", self.k_hiz.deger, self.k_hiz.ata, satir)
        self._kes_hata("hiz_siniri_kbps", k)
        # izleyici klipleri
        self.an_klip = Anahtar()
        self.an_klip.toggled.connect(self._kontrol)
        satir = k.satir("İzleyici klipleri", "Chat'te paylaşılan Kick klipleri de olay klasörüne (klipler/) indirilir.", self.an_klip)
        self._alan("kesit.izleyici_klipleri", self.an_klip.isChecked, self.an_klip.setChecked, satir)
        k.layout_().addSpacing(8)
        al.addWidget(k)

        self.kes_oner = AyarBolumu("Önerilen başlangıç payı",
                                   "Olay Detay'da işaretlediğin \"Asıl an burada\" anlarından hesaplanır. Yayıncıya göre değişebilir.")
        self.kes_oner_liste = QVBoxLayout()
        self.kes_oner_liste.setSpacing(0)
        self.kes_oner.layout_().addLayout(self.kes_oner_liste)
        self.kes_oner.layout_().addSpacing(8)
        self._oner_satir = {}
        al.addWidget(self.kes_oner)
        gl.addWidget(self.kes_ayrinti)

        # --- Disk (her zaman açık)
        self.kes_disk = AyarBolumu("Disk")
        ust = QHBoxLayout()
        ust.setSpacing(10)
        self.disk_ik = QLabel()
        self.disk_ik.setPixmap(piksel("hard-drive", 20, T.YAZI2))
        self.disk_ik.setFixedSize(20, 20)
        ust.addWidget(self.disk_ik, 0, Qt.AlignTop)
        self.disk_ozet = etiket("Disk kullanımı okunuyor…", "govde", T.YAZI, kelime=True)
        ust.addWidget(self.disk_ozet, 1)
        self.kes_disk.layout_().addLayout(ust)
        self.kes_disk.layout_().addSpacing(10)
        self.disk_cubuk = _DiskCubugu()
        self.kes_disk.layout_().addWidget(self.disk_cubuk)
        self.disk_uyari = etiket("", "govde", T.UYARI, kelime=True)
        self.disk_uyari.hide()
        self.kes_disk.layout_().addSpacing(6)
        self.kes_disk.layout_().addWidget(self.disk_uyari)
        self.kes_disk.layout_().addSpacing(12)
        alt = QHBoxLayout()
        alt.setSpacing(12)
        self.b_eski_sil = dugme_kilitle(Dugme("30 günden eski geniş kesitleri sil", "tehlike", "trash-2", 40))
        self.b_eski_sil.clicked.connect(self._eski_sil)
        self.b_eski_sil.setEnabled(False)
        alt.addWidget(self.b_eski_sil)
        self.eski_yazi = _kucuk("")
        alt.addWidget(self.eski_yazi)
        alt.addStretch()
        self.kes_disk.layout_().addLayout(alt)
        self.kes_disk.layout_().addSpacing(8)
        gl.addWidget(self.kes_disk)

        # --- okunamadı paneli
        self.kes_hata_panel = HataPaneli("Kesit ayarları okunamadı.", "Ayarlar dosyasına ulaşılamadı. Biraz sonra tekrar dene.",
                                         [("Tekrar dene", self.yukle)])
        self.kes_hata_panel.hide()
        gl.insertWidget(0, self.kes_hata_panel)

    def _kes_hata(self, anahtar, kart):
        from arayuz.ekranlar.ayarlar import _HataEtiketi
        h = _HataEtiketi()
        kart.layout_().addWidget(h)
        self._kesit_hata_et[anahtar] = h

    # ------------------------------------------------------------ yayıncı satırları
    def _kes_yay_ata(self, d):
        for slug, an in self._kes_yay.items():
            an.blockSignals(True)
            an.setChecked(bool((d or {}).get(slug, True)))
            an.blockSignals(False)
        self._kes_yay_uyari()

    def _kesit_yayincilar_yaz(self, liste):
        """Yayıncı listesi değişince (yükleme / ekle / çıkar) satırları yeniden kur; seçimleri koru."""
        if "kesit" not in self.sayfa:
            return
        eski = {s: a.isChecked() for s, a in self._kes_yay.items()}
        kayit = dict(self.kayitli.get("kesit.yayincilar") or {})
        temizle(self.kes_yay_liste)
        self._kes_yay = {}
        for slug in liste:
            f = QFrame()
            f.setFixedHeight(48)
            f.setObjectName("KesYayRow")
            f.setStyleSheet(f"QFrame#KesYayRow {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
            h = QHBoxLayout(f)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(12)
            av = QLabel()
            av.setPixmap(avatar_pixmap(slug, 28))
            av.setFixedSize(28, 28)
            av.setStyleSheet("border:none;")
            h.addWidget(av)
            ad = KisaEtiket(B.gosterim_adi(slug))
            ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; border:none;")
            h.addWidget(ad, 1)
            an = Anahtar()
            an.setAccessibleName(f"{B.gosterim_adi(slug)} için otomatik kesit")
            an.setChecked(bool(eski.get(slug, kayit.get(slug, True))))
            an.toggled.connect(self._kontrol)
            h.addWidget(an)
            self.kes_yay_liste.addWidget(f)
            self._kes_yay[slug] = an
        if "kesit.yayincilar" in self.kayitli:
            self.kayitli["kesit.yayincilar"] = {s: bool(kayit.get(s, True)) for s in liste}
        self._kes_yay_uyari()
        self._oneri_kur(liste)

    # ------------------------------------------------------------ önerilen başlangıç payı
    def _oneri_kur(self, liste):
        temizle(self.kes_oner_liste)
        self._oner_satir = {}
        self._oner_deger = {}
        for slug in liste:
            f = QFrame()
            f.setFixedHeight(48)
            f.setObjectName("KesOneriRow")
            f.setStyleSheet(f"QFrame#KesOneriRow {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
            h = QHBoxLayout(f)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(12)
            av = QLabel()
            av.setPixmap(avatar_pixmap(slug, 28))
            av.setFixedSize(28, 28)
            av.setStyleSheet("border:none;")
            h.addWidget(av)
            ad = KisaEtiket(B.gosterim_adi(slug))
            ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; border:none;")
            h.addWidget(ad, 1)
            yazi = QLabel("Okunuyor…")
            yazi.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; border:none; background:transparent;")
            h.addWidget(yazi)
            b = Dugme("Uygula", "ikincil", None, 36)
            b.setAccessibleName(f"{B.gosterim_adi(slug)} için önerilen başlangıç payını uygula")
            b.hide()
            b.clicked.connect(lambda _=False, sl=slug: self._oneri_uygula(self._oner_deger.get(sl, 25)))
            h.addWidget(b)
            self.kes_oner_liste.addWidget(f)
            self._oner_satir[slug] = (yazi, b)
        self._oneri_yaz()

    def _oneri_yukle(self):
        slugs = list(self._oner_satir)
        if not slugs:
            return

        def is_():
            sonuc = {}
            for sl in slugs:
                try:
                    sonuc[sl] = KD.onerilen_on_pay(sl)
                except Exception:       # noqa
                    sonuc[sl] = {"isaret_sayisi": 0, "esik": 20, "onerilen_sn": None, "medyan_fark_sn": None}
            return sonuc

        def ok(d):
            self._oner_veri = d
            self._oneri_yaz()
        D.arka(is_, ok=ok, hata=lambda e: None)

    def _oneri_yaz(self):
        veri = getattr(self, "_oner_veri", {}) or {}
        simdi = self.k_onpay.deger()
        for slug, (yazi, b) in self._oner_satir.items():
            d = veri.get(slug)
            if d is None:
                continue
            n, esik, oner = int(d.get("isaret_sayisi") or 0), int(d.get("esik") or 20), d.get("onerilen_sn")
            if n < esik or not oner:
                yazi.setText(f"{n} / {esik} işaret — öneri için {max(0, esik - n)} işaret daha")
                yazi.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; border:none; background:transparent;")
                b.hide()
            else:
                yazi.setText(f"Önerilen: {int(oner)} sn (şu an {simdi})")
                yazi.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; border:none; background:transparent;")
                b.setVisible(int(oner) != simdi)
                self._oner_deger[slug] = int(oner)

    def _oneri_uygula(self, sn):
        self.k_onpay.ata(max(5, min(120, int(sn))))
        self._toast("bilgi", f"Başlangıç payı {int(sn)} sn yapıldı.", "Kalıcı olması için Kaydet'e bas.")

    def _kes_yay_uyari(self):
        self.kes_yay_uyari.setVisible(bool(self._kes_yay) and not any(a.isChecked() for a in self._kes_yay.values()))

    # ------------------------------------------------------------ yükleme
    def _kesit_yuklendi(self, ayar, yayincilar):
        """_yuklendi'den: ayar = kesit_depo.kesit_ayarlari() sonucu ya da None (okunamadı)."""
        self.kes_hata_panel.setVisible(ayar is None)
        self.kes_ana.setVisible(ayar is not None)
        self.kes_ayrinti.setVisible(ayar is not None)
        self.kes_disk.setVisible(ayar is not None)
        if ayar is None:
            return
        self._kesit_tam = {k: x for k, x in ayar.items() if k not in KD.ESKI_PENCERE_ANAHTARLARI}
        yay = {s: bool((ayar.get("yayincilar") or {}).get(s, True)) for s in yayincilar}
        self.kayitli["kesit.acik"] = bool(ayar.get("acik", True))
        self.kayitli["kesit.yayincilar"] = yay
        v = KD.VARSAYILAN_KESIT_AYAR
        g = lambda ad: int(ayar.get(ad, v[ad]) or v[ad])
        self.kayitli["kesit.on_pay_sn"] = g("on_pay_sn")
        self.kayitli["kesit.son_pay_sn"] = int(ayar.get("son_pay_sn", v["son_pay_sn"]))
        self.kayitli["kesit.sure"] = (g("min_sure_sn"), g("max_sure_sn"))
        self.kayitli["kesit.genis"] = (g("genis_on_sn"), g("genis_son_sn"))
        self.kayitli["kesit.isaret_esigi"] = g("isaret_esigi")
        self.kayitli["kesit.kalite"] = ayar.get("kalite", "en_yuksek") if ayar.get("kalite") in dict(KALITE) else "en_yuksek"
        self.kayitli["kesit.saatlik_sinir"] = int(ayar.get("saatlik_sinir", 20))
        self.kayitli["kesit.hiz_siniri_kbps"] = int(ayar.get("hiz_siniri_kbps", 0) or 0)
        self.kayitli["kesit.izleyici_klipleri"] = bool(ayar.get("izleyici_klipleri", True))

    def _kesit_sonrasi(self):
        """Yayıncı satırları kurulduktan sonra: disk + öneri sayaçlarını arka planda oku."""
        if not self.kes_disk.isHidden() or self.kes_ayrinti.isVisibleTo(self):
            self._disk_yukle()
            self._oneri_yukle()

    def _disk_yukle(self):
        self.disk_ozet.setText("Disk kullanımı okunuyor…")
        D.arka(KD.disk_kullanimi, ok=self._disk_yazildi,
               hata=lambda e: self.disk_ozet.setText("Disk kullanımı okunamadı. Ayarlar'dan çıkıp tekrar gir."))

    def _disk_yazildi(self, d):
        self.disk_cubuk.ata(d)
        bos = int(d.get("bos_bayt", 0))
        self.disk_ozet.setText(f"Kesitler {boyut_metni(d.get('kesit_bayt', 0))} · Geniş kesitler {boyut_metni(d.get('genis_bayt', 0))} · "
                               f"Klipler {boyut_metni(d.get('klip_bayt', 0))} · Boş alan {boyut_metni(bos)}")
        if bos < 2 * 10 ** 9:
            self.disk_uyari.setText("Diskte yer çok az. Otomatik kesit durdu; yer açınca devam eder.")
            self.disk_uyari.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_CERCEVE}; background:transparent;")
            self.disk_uyari.show()
        elif bos < 5 * 10 ** 9:
            self.disk_uyari.setText("⚠ Diskte yer azalıyor.")
            self.disk_uyari.setStyleSheet(f"{T.tip_qss('govde')} color:{T.UYARI}; background:transparent;")
            self.disk_uyari.show()
        else:
            self.disk_uyari.hide()
        n = int(d.get("eski_genis_sayisi", 0))
        self._eski_n, self._eski_bayt = n, int(d.get("eski_genis_bayt", 0))
        self.b_eski_sil.setEnabled(n > 0)
        self.b_eski_sil.setToolTip("" if n else "30 günden eski geniş kesit yok.")
        self.eski_yazi.setText(f"({n} dosya · {boyut_metni(self._eski_bayt)})" if n else "30 günden eski geniş kesit yok.")

    def _eski_sil(self):
        n, b = getattr(self, "_eski_n", 0), getattr(self, "_eski_bayt", 0)
        if not n or not Onay.sor(self, "Eski geniş kesitler silinsin mi?",
                                 f"30 günden eski {n} geniş kesit silinecek ({boyut_metni(b)} yer açılır). Kesitler, raporlar ve diğer "
                                 f"dosyalar silinmez. Bu işlem geri alınamaz.", "Vazgeç", "Sil", tehlikeli=True):
            return
        self.b_eski_sil.yukleniyor(True)

        def ok(r):
            self.b_eski_sil.yukleniyor(False)
            self._toast("basari", f"{int(r.get('silinen', 0))} dosya silindi · {boyut_metni(r.get('bayt', 0))} yer açıldı.")
            self._disk_yukle()

        def hata(e):
            self.b_eski_sil.yukleniyor(False)
            self._toast("hata", "Dosyalar silinemedi", D.hata_metni(e))
        D.arka(KD.eski_genis_sil, ok=ok, hata=hata)

    # ------------------------------------------------------------ doğrulama / kaydetme
    def _kesit_sozluk(self) -> dict:
        a = dict(self._kesit_tam)
        a.update({"acik": self._deger("kesit.acik"), "yayincilar": self._deger("kesit.yayincilar"),
                  "on_pay_sn": self._deger("kesit.on_pay_sn"), "son_pay_sn": self._deger("kesit.son_pay_sn"),
                  "min_sure_sn": self._deger("kesit.sure")[0], "max_sure_sn": self._deger("kesit.sure")[1],
                  "genis_on_sn": self._deger("kesit.genis")[0], "genis_son_sn": self._deger("kesit.genis")[1],
                  "isaret_esigi": self._deger("kesit.isaret_esigi"),
                  "kalite": self._deger("kesit.kalite"), "saatlik_sinir": self._deger("kesit.saatlik_sinir"),
                  "hiz_siniri_kbps": self._deger("kesit.hiz_siniri_kbps"), "izleyici_klipleri": self._deger("kesit.izleyici_klipleri")})
        return a

    def _kesit_kontrol(self):
        """_kontrol'den: pasifleştirme, uyarılar, satır içi hatalar. True = hata yok."""
        if "kesit.acik" not in self.alanlar:
            return True
        acik = self.an_kesit.isChecked()
        if self.kes_ayrinti.graphicsEffect() is None:
            self.kes_ayrinti.setGraphicsEffect(QGraphicsOpacityEffect(self.kes_ayrinti))
        self.kes_ayrinti.graphicsEffect().setOpacity(1.0 if acik else 0.4)
        self.kes_ayrinti.setEnabled(acik)
        self._kes_yay_uyari()
        self.k_saat_not.setVisible(self.k_saat.value() > 30)
        self._oneri_yaz()
        try:
            h = KD.kesit_ayar_dogrula(self._kesit_sozluk())
        except Exception:       # noqa
            h = {}
        esle = {"on_pay_sn": "on_pay_sn", "son_pay_sn": "son_pay_sn", "min_sure_sn": "sure", "max_sure_sn": "sure",
                "genis_on_sn": "genis", "genis_son_sn": "genis", "isaret_esigi": "isaret_esigi",
                "kesit_once_sn": "on_pay_sn", "kesit_sonra_sn": "son_pay_sn", "genis_once_sn": "genis", "genis_sonra_sn": "genis",
                "saatlik_sinir": "saatlik_sinir", "hiz_siniri_kbps": "hiz_siniri_kbps"}
        metin = {}
        for alan, m in h.items():
            ad = esle.get(alan)
            if ad and ad not in metin:
                metin[ad] = m
        for ad, et in self._kesit_hata_et.items():
            et.goster(metin.get(ad, ""))
        return not metin
