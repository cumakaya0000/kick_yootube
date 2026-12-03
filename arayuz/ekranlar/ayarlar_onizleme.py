"""Ayarlar → Önizleme bölümü (tasarım §17.3, servis_api §14). `AyarlarSayfasi` bu mixin'i kalıtır.

Alanlar (self.alanlar anahtarları): onizleme.acik (anahtar; servisteki `kapali`nın tersi) · onizleme.kart_sikligi_sn ·
onizleme.detay_video · onizleme.gunluk_sinir_mb (None = sınırsız). Kaydet: servis.onizleme_ayar_kaydet. Doğrulama: servis.onizleme_ayar_dogrula.
Tahmini kullanım: servis.onizleme_tahmin(canlı sayısı, kart sn) — arka planda, 500 ms gecikmeli."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QSpinBox, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Segment
from arayuz.ortak.bilesenler2 import Anahtar, AyarBolumu, etiket, ikon_dugme
from arayuz.ortak.ikon import piksel
from PySide6.QtWidgets import QLabel

SIKLIKLAR = [4, 6, 10, 15, 60]
VARSAYILAN_SINIR_MB = 500
VARSAYILAN_BEKCI_MB = 1024
ALAN_ESLE = {"kart_sikligi_sn": "kart_sikligi_sn", "detay_video": "detay_video", "kapali": "acik", "gunluk_sinir_mb": "gunluk_sinir_mb"}


def sure_metni(sn: int) -> str:
    sn = int(sn)
    if sn < 60:
        return f"{sn} sn"
    s, d = divmod(sn // 60, 60)
    return (f"{s} saat {d} dk" if d else f"{s} saat") if s else f"{d} dk"


def mb_metni(x) -> str:
    return f"{int(round(float(x))):,}".replace(",", ".")


class OnizlemeAyarMixin:
    # ------------------------------------------------------------ kurulum
    def _onizleme_kur(self):
        gl = self.sayfa["onizleme"]
        self._onz_hata_et = {}
        self._onz_canli = 0
        self._onz_bugun_mb = 0.0
        self._onz_t = QTimer(self)
        self._onz_t.setSingleShot(True)
        self._onz_t.setInterval(400)
        self._onz_t.timeout.connect(self._onz_tahmin_iste)

        k = AyarBolumu("Canlı önizleme", "Anında uygulanır; yeniden başlatma gerekmez.")
        self.an_onz = Anahtar(True)
        self.an_onz.toggled.connect(self._kontrol)
        s = k.satir("Canlı önizleme", "Kartlarda ve yayıncı sayfasında yayını canlı gösterir. Kapatırsan hiç veri harcanmaz.", self.an_onz)
        self._alan("onizleme.acik", self.an_onz.isChecked, self.an_onz.setChecked, s)
        gl.addWidget(k)

        self.onz_ayrinti = QWidget()
        al = QVBoxLayout(self.onz_ayrinti)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(16)
        k2 = AyarBolumu("Önizleme ayarları")
        # kare sıklığı
        self.onz_sik = Segment([f"{x} sn" for x in SIKLIKLAR], 1)
        self.onz_sik.secildi.connect(lambda _: self._kontrol())
        sw = QWidget()
        sh = QHBoxLayout(sw)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(8)
        sh.addWidget(self.onz_sik)
        self.onz_sik_sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön", "hayalet", 36)
        self.onz_sik_sifirla.clicked.connect(lambda: self.onz_sik.sec(1))
        sh.addWidget(self.onz_sik_sifirla)
        s = k2.satir("Kart kare sıklığı", "Ana Ekran'daki yayıncı kartlarında resim bu sıklıkla yenilenir. Seyrek seçersen daha az veri gider.", sw)
        self._alan("onizleme.kart_sikligi_sn", lambda: SIKLIKLAR[self.onz_sik.i],
                   lambda v: self.onz_sik.sec(SIKLIKLAR.index(v) if v in SIKLIKLAR else 1, yay=False), s)
        self._onz_hata(k2, "kart_sikligi_sn")
        # detay videosu
        self.an_onz_video = Anahtar(True)
        self.an_onz_video.toggled.connect(self._kontrol)
        s = k2.satir("Detay videosu", "Yayıncı sayfasında canlı video gösterilir. Kapalıyken yalnız chat akar.", self.an_onz_video)
        self._alan("onizleme.detay_video", self.an_onz_video.isChecked, self.an_onz_video.setChecked, s)
        # günlük sınır
        self.an_onz_sinir = Anahtar(False)
        self.an_onz_sinir.setAccessibleName("Sınır koy")
        self.onz_mb = QSpinBox()
        self.onz_mb.setRange(0, 10_000_000)
        self.onz_mb.setValue(VARSAYILAN_SINIR_MB)
        self.onz_mb.setSingleStep(50)
        self.onz_mb.setFixedWidth(88)
        self.onz_mb.setMinimumHeight(36)
        self.onz_mb.setAccessibleName("Günlük veri sınırı (MB)")
        self.onz_mb_et = etiket("MB / gün", "kucuk", T.YAZI2)
        self.an_onz_sinir.toggled.connect(self._onz_sinir_gorunum)
        self.an_onz_sinir.toggled.connect(self._kontrol)
        self.onz_mb.valueChanged.connect(self._kontrol)
        self.onz_sinir_et = etiket("Sınır koy", "kucuk", T.YAZI2)
        self.onz_sinirsiz = etiket("Sınırsız", "govde_k", T.YAZI)
        gw = QWidget()
        gh = QHBoxLayout(gw)
        gh.setContentsMargins(0, 0, 0, 0)
        gh.setSpacing(8)
        for w in (self.onz_sinirsiz, self.an_onz_sinir, self.onz_mb, self.onz_mb_et):
            gh.addWidget(w)
        self.onz_sinir_sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön (sınırsız)", "hayalet", 36)
        self.onz_sinir_sifirla.clicked.connect(lambda: self.an_onz_sinir.setChecked(False))
        gh.addWidget(self.onz_sinir_sifirla)
        s = k2.satir("Günlük veri sınırı", "Bugünkü önizleme bu miktara ulaşınca durur. Chat ve kesit etkilenmez. Her gece 00:00'da sıfırlanır. "
                                           "Anahtar kapalıyken sınır yoktur (Sınırsız).", gw)
        self._alan("onizleme.gunluk_sinir_mb", lambda: self.onz_mb.value() if self.an_onz_sinir.isChecked() else None, self._onz_sinir_ata, s)
        self._onz_hata(k2, "gunluk_sinir_mb")
        # bellek bekçisi (servis_api §15): uygulama bu belleği aşarsa önizleme durur
        self.onz_bekci = QSpinBox()
        self.onz_bekci.setRange(0, 10_000_000)
        self.onz_bekci.setValue(VARSAYILAN_BEKCI_MB)
        self.onz_bekci.setSingleStep(128)
        self.onz_bekci.setFixedWidth(96)
        self.onz_bekci.setMinimumHeight(36)
        self.onz_bekci.setAccessibleName("Bellek eşiği (MB)")
        self.onz_bekci.valueChanged.connect(self._kontrol)
        self.onz_bekci_sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön (1024 MB)", "hayalet", 36)
        self.onz_bekci_sifirla.clicked.connect(lambda: self.onz_bekci.setValue(VARSAYILAN_BEKCI_MB))
        bw = QWidget()
        bh = QHBoxLayout(bw)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.setSpacing(8)
        for w in (self.onz_bekci, etiket("MB", "kucuk", T.YAZI2), self.onz_bekci_sifirla):
            bh.addWidget(w)
        s = k2.satir("Bellek eşiği", "Uygulama bu belleği aşarsa önizleme durur; chat ve kesit sürer.", bw)
        self._alan("onizleme.bekci_mb", self.onz_bekci.value, lambda v: self.onz_bekci.setValue(int(v) if isinstance(v, (int, float)) and v >= 0 else VARSAYILAN_BEKCI_MB), s)
        self._onz_hata(k2, "bekci_mb")
        k2.layout_().addSpacing(8)
        al.addWidget(k2)
        gl.addWidget(self.onz_ayrinti)

        # tahmini kullanım kutusu
        self.onz_kutu = QFrame()
        self.onz_kutu.setObjectName("OnzKutu")
        self.onz_kutu.setStyleSheet(f"QFrame#OnzKutu {{ background:{T.BILGI_SOLUK}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px; }}")
        kh = QHBoxLayout(self.onz_kutu)
        kh.setContentsMargins(20, 16, 20, 16)
        kh.setSpacing(12)
        ik = QLabel()
        ik.setPixmap(piksel("info", 18, T.BILGI))
        ik.setFixedSize(18, 18)
        ik.setStyleSheet("background:transparent;")
        kh.addWidget(ik, 0, Qt.AlignTop)
        kv = QVBoxLayout()
        kv.setSpacing(4)
        self.onz_tahmin = etiket("Tahmin hesaplanıyor…", "govde", T.YAZI, kelime=True)
        self.onz_bugun = etiket("Bugün şimdiye kadar: 0 MB", "kucuk", T.YAZI2, kelime=True)
        self.onz_kalan = etiket("", "kucuk", T.YAZI2, kelime=True)
        self.onz_kalan.hide()
        for w in (self.onz_tahmin, self.onz_bugun, self.onz_kalan):
            kv.addWidget(w)
        kh.addLayout(kv, 1)
        gl.addWidget(self.onz_kutu)

    def _onz_hata(self, kart, anahtar):
        from arayuz.ekranlar.ayarlar import _HataEtiketi
        h = _HataEtiketi()
        kart.layout_().addWidget(h)
        self._onz_hata_et[anahtar] = h

    def _onz_sinir_gorunum(self, *_):
        from arayuz.ortak import sinirlar as SN
        a = self.an_onz_sinir.isChecked() and SN.acik()          # genel sınırlar kapalıyken günlük MB alanı yerine "Sınırsız" yazar
        self.onz_mb.setVisible(a)
        self.onz_mb_et.setVisible(a)
        self.onz_sinirsiz.setVisible(not a)

    def _onz_sinir_ata(self, v):
        for w in (self.an_onz_sinir, self.onz_mb):
            w.blockSignals(True)
        if v:
            self.an_onz_sinir.setChecked(True)
            self.onz_mb.setValue(int(v))
        else:
            self.an_onz_sinir.setChecked(False)
            self.onz_mb.setValue(VARSAYILAN_SINIR_MB)
        for w in (self.an_onz_sinir, self.onz_mb):
            w.blockSignals(False)
        self._onz_sinir_gorunum()

    # ------------------------------------------------------------ yükleme
    def _onizleme_yuklendi(self, ayar):
        """_yuklendi'den. ayar = servis.onizleme_ayar_oku() sonucu ya da None."""
        a = ayar if isinstance(ayar, dict) else {}
        sik = a.get("kart_sikligi_sn", 6)
        sinir = a.get("gunluk_sinir_mb")
        self.kayitli["onizleme.acik"] = not bool(a.get("kapali", False))
        self.kayitli["onizleme.kart_sikligi_sn"] = sik if sik in SIKLIKLAR else 6
        self.kayitli["onizleme.detay_video"] = bool(a.get("detay_video", True))
        self.kayitli["onizleme.gunluk_sinir_mb"] = int(sinir) if sinir else None
        try:
            b = int(a.get("bekci_mb", VARSAYILAN_BEKCI_MB))
        except (TypeError, ValueError):
            b = VARSAYILAN_BEKCI_MB
        self.kayitli["onizleme.bekci_mb"] = b if b >= 0 else VARSAYILAN_BEKCI_MB

    def _onizleme_sonrasi(self):
        """Ayarlar açılınca bugünkü kullanım + canlı yayıncı sayısı + tahmin."""
        self._onz_yenile()

    def _onz_yenile(self):
        try:
            self._onz_canli = sum(1 for ad in (self.depo.yayincilar if self.depo is not None else []) if self.depo.canli_mi(ad))
        except Exception:       # noqa
            self._onz_canli = 0
        D.arka(lambda: D.sv.onizleme_kullanim(), ok=self._onz_kullanim_yaz, hata=lambda e: None)
        self._onz_t.start()

    def _onz_kullanim_yaz(self, k):
        if isinstance(k, dict):
            self._onz_bugun_mb = float(k.get("bugun_mb", 0) or 0)
        self.onz_bugun.setText(f"Bugün şimdiye kadar: {mb_metni(self._onz_bugun_mb)} MB")

    # ------------------------------------------------------------ kontrol
    def _onz_sozluk(self) -> dict:
        return {"kart_sikligi_sn": self._deger("onizleme.kart_sikligi_sn"), "detay_video": self._deger("onizleme.detay_video"),
                "kapali": not self._deger("onizleme.acik"), "gunluk_sinir_mb": self._deger("onizleme.gunluk_sinir_mb"),
                "bekci_mb": self._deger("onizleme.bekci_mb")}

    def _onizleme_kontrol(self):
        """_kontrol'den: pasifleştirme, doğrulama, tahmin. True = hata yok."""
        if "onizleme.acik" not in self.alanlar:
            return True
        acik = self.an_onz.isChecked()
        if self.onz_ayrinti.graphicsEffect() is None:
            self.onz_ayrinti.setGraphicsEffect(QGraphicsOpacityEffect(self.onz_ayrinti))
        self.onz_ayrinti.graphicsEffect().setOpacity(1.0 if acik else 0.4)
        self.onz_ayrinti.setEnabled(acik)
        self.onz_ayrinti.setToolTip("" if acik else "Önizleme kapalı")
        self._onz_sinir_gorunum()
        try:
            _, h = D.sv.onizleme_ayar_dogrula(self._onz_sozluk())
        except Exception:       # noqa
            h = {}
        if "gunluk_sinir_mb" not in h and self.an_onz_sinir.isChecked() and not 10 <= self.onz_mb.value() <= 100000:
            h["gunluk_sinir_mb"] = "10 ile 100.000 MB arasında olmalı"
        elif "gunluk_sinir_mb" in h:
            h["gunluk_sinir_mb"] = "10 ile 100.000 MB arasında olmalı"
        if not 256 <= self.onz_bekci.value() <= 32768:
            h["bekci_mb"] = "256 ile 32.768 MB arasında olmalı"
        elif "bekci_mb" in h:
            h["bekci_mb"] = "256 ile 32.768 MB arasında olmalı"
        for ad, et in self._onz_hata_et.items():
            et.goster(h.get(ad, ""))
        self._onz_t.start()
        return not h

    def _onz_tahmin_iste(self):
        sn = SIKLIKLAR[self.onz_sik.i]
        n = self._onz_canli
        D.arka(lambda: D.sv.onizleme_tahmin(n, sn), ok=lambda r: self._onz_tahmin_yaz(r, n, sn), hata=lambda e: None)

    def _onz_tahmin_yaz(self, r, n, sn):
        if not isinstance(r, dict):
            return
        if not self.an_onz.isChecked():
            self.onz_tahmin.setText("Önizleme kapalı; veri harcanmıyor.")
            self.onz_kalan.hide()
            return
        kart, detay = float(r.get("kart_mb_saat", 0)), float(r.get("detay_mb_saat", 0))
        video = self.an_onz_video.isChecked()
        if n <= 0:
            m = "Şu an canlı yayıncı yok; veri harcanmıyor."
        else:
            m = f"{n} canlı yayıncı · {sn} sn → ~{mb_metni(kart)} MB/saat · " + (f"detay videosu ~{mb_metni(detay)} MB/saat" if video else "detay videosu kapalı")
        self.onz_tahmin.setText(m)
        sinir = self._deger("onizleme.gunluk_sinir_mb")
        saatlik = kart + (detay if video else 0)
        if sinir and saatlik > 0 and n > 0:
            kalan = max(0.0, float(sinir) - self._onz_bugun_mb) / saatlik * 3600
            self.onz_kalan.setText(f"Sınır {mb_metni(sinir)} MB ise bu hızla ~{sure_metni(kalan)} yeter.")
            self.onz_kalan.show()
        else:
            self.onz_kalan.hide()

    # ------------------------------------------------------------ kaydetme
    def _onizleme_kaydet_alanlari(self, degisen: list) -> dict:
        """Değişen onizleme.* alanlarından servis anahtar sözlüğü."""
        s = self._onz_sozluk()
        out = {}
        if "onizleme.acik" in degisen:
            out["kapali"] = s["kapali"]
        for k in ("kart_sikligi_sn", "detay_video", "gunluk_sinir_mb", "bekci_mb"):
            if "onizleme." + k in degisen:
                out[k] = s[k]
        return out

    def _onizleme_hata_goster(self, hatalar: dict):
        for a, m in (hatalar or {}).items():
            et = self._onz_hata_et.get(a)
            if et is not None:
                et.goster(m)
