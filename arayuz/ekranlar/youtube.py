"""YouTube ekranı (tasarım v3.3). pencere.py: YouTubeEkrani(depo, pencere). Parametre: ac(olay=(tarih, no) | Olay, dosya="kesit"|"oto_edit"|<yol>).
Program hiçbir videoyu kendiliğinden yüklemez; yüklemeler Gizli başlar. Ağ/disk işleri iş parçacığında; çizim ≤1 Hz (veri değişmezse yenilenmez)."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from arayuz import depo_f2 as D
from arayuz import depo_youtube as Y
from arayuz.ekranlar.youtube_duzenleyici import YuklemeDuzenleyici
from arayuz.ekranlar.youtube_kuyruk import YuklemeKuyrugu, ZamanlaDiyalogu
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Rozet, SayacKutusu
from arayuz.ortak.bilesenler2 import BosDurum, Dugme, HataPaneli, Iskelet, KisaEtiket, Onay, dugme_kilitle, etiket
from arayuz.ortak.ikon import piksel
from arayuz.ortak.kartlar import Sayfa
from arayuz.ortak.v3_bilesenler import HesapYokKarti, SahteVeriBandi, SinirKutusu

YOKLA_MS = 20_000
KUYRUK_MS = 2_000
GUVENCE = "Hiçbir şey kendiliğinden yüklenmez ya da yayınlanmaz. Yüklemeler Gizli başlar. Bu program YouTube'dan hiçbir şey silmez."


class _Kart(QFrame):
    def __init__(self, baslik="", sag: QWidget | None = None, ic=16):
        super().__init__()
        self.setObjectName("Kart")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(ic, 14, ic, ic)
        self.v.setSpacing(10)
        if baslik or sag:
            h = QHBoxLayout()
            h.setSpacing(8)
            self.baslik = etiket(baslik.upper(), "mikro", T.YAZI2)
            h.addWidget(self.baslik)
            h.addStretch(1)
            if sag is not None:
                h.addWidget(sag)
            self.v.addLayout(h)


class _Guvence(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("Guvence")
        self.setMinimumHeight(28)
        self.setStyleSheet(f"QFrame#Guvence {{ background:{T.CANLI_SOLUK}; border:1px solid {T.rgba(T.CANLI, .3)}; border-radius:{T.R_GIRIS}px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 4, 12, 4)
        h.setSpacing(8)
        ik = QLabel()
        ik.setPixmap(piksel("shield-check", 16, T.CANLI))
        ik.setFixedSize(16, 16)
        ik.setStyleSheet("background:transparent; border:none;")
        h.addWidget(ik, 0, Qt.AlignTop)
        t = QLabel(GUVENCE)
        t.setWordWrap(True)
        t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI}; background:transparent; border:none;")
        t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        h.addWidget(t, 1)


class _SaatlikGrafik(QWidget):
    """Saatlik izlenme artışı çubukları (son 48 saat). Veri değişmedikçe yeniden çizilmez."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(160)
        self.setFixedHeight(160)
        self._v: list = []
        self._imza = None
        self.setAccessibleName("Son 48 saatin saatlik izlenme artışı")

    def ata(self, seri: list):
        imza = tuple(seri)
        if imza == self._imza:
            return
        self._imza, self._v = imza, list(seri)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(T.CIZGI), 1))
        p.drawLine(0, h - 20, w, h - 20)
        if not self._v:
            return
        en = max(self._v) or 1
        n = len(self._v)
        adim = w / max(n, 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.MARKA))
        for i, d in enumerate(self._v):
            bh = (h - 32) * (d / en)
            p.drawRoundedRect(QRectF(i * adim + 1, h - 20 - bh, max(2.0, adim - 2), max(bh, 1)), 2, 2)
        p.setPen(QColor(T.YAZI3))
        p.setFont(T.tip("kucuk"))
        p.drawText(QRectF(0, h - 18, 80, 16), Qt.AlignLeft | Qt.AlignVCenter, "48 sa önce")
        p.drawText(QRectF(w - 80, h - 18, 80, 16), Qt.AlignRight | Qt.AlignVCenter, "şimdi")
        p.drawText(QRectF(0, 0, w, 14), Qt.AlignRight | Qt.AlignVCenter, f"en çok {en} / saat")


class _VideoSatiri(QFrame):
    def __init__(self, v, dar):
        super().__init__()
        self.setObjectName("VideoSatiri")
        self.setStyleSheet(f"QFrame#VideoSatiri {{ background:transparent; border:none; border-bottom:1px solid {T.CIZGI}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(12)
        gizli = {"private": ("Gizli", "gri"), "unlisted": ("Listelenmemiş", "bilgi"), "public": ("Herkese açık", "canli")}.get(v.get("gizlilik"), ("", "gri"))
        sol = QVBoxLayout()
        sol.setSpacing(2)
        b = KisaEtiket(v.get("baslik") or "(başlıksız)")
        b.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        b.setToolTip(v.get("baslik") or "")
        sol.addWidget(b)
        sayilar = f"{Y.sayi(v.get('izlenme'))} izlenme · {Y.sayi(v.get('begeni'))} beğeni · {Y.sayi(v.get('yorum'))} yorum"
        a = QLabel(f"{str(v.get('tarih') or '')[:10]} · {sayilar}" if dar else str(v.get("tarih") or "")[:10])
        a.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        sol.addWidget(a)
        h.addLayout(sol, 1)
        if not dar:
            for m in (f"{Y.sayi(v.get('izlenme'))} izlenme", f"{Y.sayi(v.get('begeni'))} beğeni", f"{Y.sayi(v.get('yorum'))} yorum"):
                t = QLabel(m)
                t.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2}; background:transparent;")
                h.addWidget(t)
        if gizli[0]:
            from arayuz.ortak.bilesenler2 import Cip
            h.addWidget(Cip(gizli[0], gizli[1]))
        if v.get("url"):
            ac = Dugme("", "hayalet", "external-link", 36, ipucu="YouTube'da aç")
            ac.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(v["url"])))
            h.addWidget(ac)


class YouTubeEkrani(Sayfa):
    def __init__(self, depo=None, pencere=None):
        super().__init__(depo, pencere)
        self.setObjectName("YouTubeEkrani")
        self.veri: dict = {}
        self._yukleniyor = False
        self._kuyruk_okuyor = False
        self._imza = None
        self._baglaniyor = False
        self._istek = None                      # ac(olay=…) ile gelen yükleme isteği
        self._sec_video = 0
        self._yerlesim = None
        self.kok.setSpacing(16)
        self._kur()
        self._t = QTimer(self); self._t.setInterval(YOKLA_MS); self._t.timeout.connect(self.yukle)
        self._tk = QTimer(self); self._tk.setInterval(KUYRUK_MS); self._tk.timeout.connect(self._kuyruk_yokla)
        self._bg = QTimer(self); self._bg.setInterval(1000); self._bg.timeout.connect(self._baglan_yokla)
        self.sinif_degisti.connect(lambda s: self._yerlestir())
        Y.zamanlayicilari_baslat(self)

    # ------------------------------------------------------------ sayfa kancaları
    def baslik(self):
        return "YouTube"

    def yol(self):
        return []

    def ac(self, olay=None, dosya=None, **kw):
        if olay is not None:
            self._istek = (olay, dosya)
        self.yukle()
        self._istek_isle()

    def gorundu(self):
        self._t.start()
        self._tk.start()
        self.yukle()

    def gizlendi(self):
        self._t.stop()
        self._tk.stop()
        self._bg.stop()

    # ------------------------------------------------------------ kurulum
    def _kur(self):
        self.guvence = _Guvence()
        self.kok.addWidget(self.guvence)
        self.sahte = SahteVeriBandi()
        self.sahte.hide()
        self.kok.addWidget(self.sahte)
        self.uyari_yer = QVBoxLayout()
        self.uyari_yer.setSpacing(8)
        self.kok.addLayout(self.uyari_yer)
        self.hesap_yer = QVBoxLayout()
        self.kok.addLayout(self.hesap_yer)
        # başlık satırı
        self.ust = QFrame()
        uh = QHBoxLayout(self.ust)
        uh.setContentsMargins(0, 0, 0, 0)
        uh.setSpacing(12)
        ik = QLabel()
        ik.setPixmap(piksel("youtube", 28, T.MARKA))
        uh.addWidget(ik)
        kol = QVBoxLayout()
        kol.setSpacing(0)
        self.sayfa_baslik = etiket("YouTube", "baslik1")
        self.kanal_et = etiket("", "kucuk", T.YAZI2)
        kol.addWidget(self.sayfa_baslik)
        kol.addWidget(self.kanal_et)
        uh.addLayout(kol)
        self.rozet = Rozet("BAĞLI", "canli")
        uh.addWidget(self.rozet)
        uh.addStretch(1)
        self.b_kanal = Dugme("Kanalı aç", "ikincil", "external-link", 36)
        self.b_kanal.clicked.connect(self._kanal_ac)
        self.b_kes = Dugme("Bağlantıyı kes", "hayalet", "x", 36)
        self.b_kes.clicked.connect(self._baglantiyi_kes)
        uh.addWidget(dugme_kilitle(self.b_kanal))
        uh.addWidget(dugme_kilitle(self.b_kes))
        self.kok.addWidget(self.ust)
        # özet
        self.ozet = QFrame()
        self.ozet.setObjectName("Kart")
        oh = QHBoxLayout(self.ozet)
        oh.setContentsMargins(20, 14, 20, 14)
        oh.setSpacing(24)
        self.s_abone, self.s_izlenme, self.s_video = SayacKutusu("Abone", "0", buyuk=False), SayacKutusu("İzlenme", "0", buyuk=False), SayacKutusu("Video", "0", buyuk=False)
        for s in (self.s_abone, self.s_izlenme, self.s_video):
            oh.addWidget(s, 1)
        # kuyruk
        self.b_kesit = Dugme("Kesit seç", "ikincil", "plus", 36)
        self.b_kesit.clicked.connect(self._kesit_sec)
        self.kuyruk_k = _Kart("Yükleme kuyruğu", dugme_kilitle(self.b_kesit))
        self.kuyruk_not = etiket("Zamanlama yalnız bu programda tutulur. Saat gelince program açık olmalı.", "kucuk", T.YAZI2, kelime=True)
        self.kuyruk_k.v.addWidget(self.kuyruk_not)
        self.kuyruk = YuklemeKuyrugu()
        self.kuyruk.eylem.connect(self._kuyruk_eylem)
        self.kuyruk_k.v.addWidget(self.kuyruk)
        # son videolar
        self.videolar_k = _Kart("Son videolar")
        self.videolar_l = QVBoxLayout()
        self.videolar_l.setSpacing(0)
        self.videolar_k.v.addLayout(self.videolar_l)
        # 48 saat
        self.combo = QComboBox()
        self.combo.setAccessibleName("Video seç")
        self.combo.setMinimumWidth(180)
        self.combo.setStyleSheet(f"QComboBox {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; color:{T.YAZI}; padding:4px 10px; min-height:28px; }}")
        self.combo.currentIndexChanged.connect(self._video_degisti)
        self.perf_k = _Kart("48 saat performansı", self.combo)
        self.grafik = _SaatlikGrafik()
        self.perf_k.v.addWidget(self.grafik)
        self.perf_bos = BosDurum("clock", "Henüz 48 saatlik kayıt birikmedi.", "Program açık kaldıkça saatte bir kayıt alınır.")
        self.perf_k.v.addWidget(self.perf_bos)
        self.perf_k.v.addWidget(etiket("İzlenme sayıları YouTube'dan gecikmeli gelir; saatlik değerler bizim anlık kayıtlarımızdır.", "kucuk", T.YAZI2, kelime=True))
        # kota
        self.kota_k = _Kart("Kota")
        self.kota_cubuk = QFrame()
        self.kota_cubuk.setFixedHeight(8)
        self.kota_dolu = QFrame(self.kota_cubuk)
        self.kota_cubuk.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:4px;")
        self.kota_et = etiket("", "kucuk", T.YAZI2, kelime=True)
        self.kota_k.v.addWidget(self.kota_cubuk)
        self.kota_k.v.addWidget(self.kota_et)
        # sınırlar
        self.sinir_yer = QVBoxLayout()
        self.sinir = None
        # düzen
        self.govde = QWidget()
        self.gl = QGridLayout(self.govde)
        self.gl.setContentsMargins(0, 0, 0, 0)
        self.gl.setHorizontalSpacing(16)
        self.gl.setVerticalSpacing(16)
        self.kok.addWidget(self.govde)
        self.yuk_iskelet = Iskelet(None, 160)
        self.kok.addWidget(self.yuk_iskelet)
        self.hata_yer = QVBoxLayout()
        self.kok.addLayout(self.hata_yer)
        self.kok.addStretch(1)
        self._yerlestir()

    def _yerlestir(self):
        genis = self.icerik_genislik() >= 1100
        dar = self.icerik_genislik() < 960
        if (genis, dar) == self._yerlesim:
            return
        self._yerlesim = (genis, dar)
        for w in (self.ozet, self.kuyruk_k, self.videolar_k, self.perf_k, self.kota_k, *( [self.sinir] if self.sinir else [])):
            w.setParent(None)
        for i in range(self.gl.count()):
            self.gl.takeAt(0)
        self.gl.setColumnStretch(0, 0); self.gl.setColumnStretch(1, 0)
        sinir = [self.sinir] if self.sinir else []
        if genis:
            sol = QVBoxLayout(); sag = QVBoxLayout()
            self.gl.setColumnStretch(0, 2); self.gl.setColumnStretch(1, 1)
            for w in (self.kuyruk_k, self.videolar_k):
                sol.addWidget(w)
            for w in (self.ozet, self.perf_k, self.kota_k, *sinir):
                sag.addWidget(w)
            sol.addStretch(1); sag.addStretch(1)
            for c, l in ((0, sol), (1, sag)):
                k = QWidget(); k.setLayout(l); l.setContentsMargins(0, 0, 0, 0); self.gl.addWidget(k, 0, c)
                setattr(self, f"_kol{c}", k)
        else:
            self.gl.setColumnStretch(0, 1)
            for r, w in enumerate((self.ozet, self.kuyruk_k, self.videolar_k, self.perf_k, self.kota_k, *sinir)):
                self.gl.addWidget(w, r, 0)
        self.kuyruk.dar_ata(dar)
        self._videolari_yaz()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.icerik.setMinimumWidth(min(self.viewport().width(), T.ICERIK_EN_COK))
        QTimer.singleShot(0, self._yerlestir)

    # ------------------------------------------------------------ veri
    def yukle(self):
        if self._yukleniyor:
            return
        try:
            if self.window().isMinimized():
                return
        except RuntimeError:
            return
        self._yukleniyor = True
        if not self.veri:
            self.yuk_iskelet.show()
        D.arka(Y.hepsini_oku, ok=self._geldi, hata=self._hata)

    def _hata(self, e):
        self._yukleniyor = False
        self.yuk_iskelet.hide()
        if self.veri:
            return
        self._temizle(self.hata_yer)
        self.hata_yer.addWidget(HataPaneli("YouTube bilgileri okunamadı.", D.hata_metni(e), [("Tekrar dene", self.yukle)]))
        self.govde.hide()

    @staticmethod
    def _temizle(l):
        while l.count():
            w = l.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _geldi(self, v):
        self._yukleniyor = False
        self.yuk_iskelet.hide()
        self._temizle(self.hata_yer)
        self.govde.show()
        self.veri = v
        self._yaz()
        self._istek_isle()

    def _yaz(self):
        v = self.veri
        d = v.get("durum") or {}
        kanal = v.get("kanal") or {}
        bagli = bool(d.get("bagli"))
        taklit = bool(d.get("taklit") or kanal.get("taklit") or Y.taklit_mi() or (not bagli and kanal and not kanal.get("hata")))
        self.sahte.setVisible(taklit)
        # uyarılar (yeniden bağlan / kalan gün)
        self._temizle(self.uyari_yer)
        if d.get("durum") == "yeniden_baglan":
            self.uyari_yer.addWidget(self._uyari("YouTube bağlantının süresi doldu.", "Yeniden bağla", self._baglan_baslat))
        elif bagli and not d.get("taklit") and d.get("kalan_gun") is not None and d["kalan_gun"] <= 2:
            self.uyari_yer.addWidget(self._uyari(f"Bağlantın {max(1, round(d['kalan_gun']))} gün içinde sona erecek.", "Şimdi yenile", self._baglan_baslat))
        # hesap yok
        self._temizle(self.hesap_yer)
        if not bagli:
            self.hesap_yer.addWidget(self._hesap_yok(d))
        self.ust.setVisible(bagli)
        if bagli:
            self.kanal_et.setText(f"Kanal: {kanal.get('kanal_adi') or d.get('kanal_adi') or '—'}".replace(" —", ""))
            self.b_kanal.setEnabled(bool(kanal.get("kanal_id")))
            self.b_kes.setVisible(not d.get("taklit"))
        ab = "Gizli" if kanal.get("abone_gizli") else Y.sayi(kanal.get("abone"))
        self.s_abone.ayarla(ab)
        self.s_izlenme.ayarla(Y.sayi(kanal.get("izlenme")))
        self.s_video.ayarla(Y.sayi(kanal.get("video_sayisi")))
        self._kuyruk_yaz(v.get("kuyruk") or [])
        self._videolari_yaz()
        self._perf_yaz()
        self._kota_yaz()
        self._sinir_yaz()
        self._yokla_ayari()

    def _uyari(self, metin, dugme, cb):
        f = QFrame()
        f.setObjectName("Uyari")
        f.setStyleSheet(f"QFrame#Uyari {{ background:{T.UYARI_SOLUK}; border:1px solid {T.UYARI_CERCEVE}; border-left:3px solid {T.UYARI}; border-radius:{T.R_GIRIS}px; }}")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 8, 12, 8)
        t = QLabel(metin)
        t.setWordWrap(True)
        t.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent; border:none;")
        h.addWidget(t, 1)
        b = Dugme(dugme, "ikincil", "refresh-cw", 36)
        b.clicked.connect(cb)
        h.addWidget(dugme_kilitle(b))
        return f

    # ---- hesap yok / bağlantı
    def _hesap_yok(self, d):
        k = QWidget()
        v = QVBoxLayout(k)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        kart = HesapYokKarti("YouTube hesabın bağlı değil",
                             "Videoları buradan yükleyebilmek ve kanal bilgilerini görmek için Google'dan indirdiğin anahtar dosyasını seç, sonra hesabını bağla.",
                             ("Google dosyasını seç", self._dosya_sec))
        v.addWidget(kart)
        self._adim = etiket("", "kucuk", T.YAZI2, kelime=True)
        if d.get("istemci_gizli_var"):
            self._adim.setText("Dosya kaydedildi ✓ Şimdi hesabını bağla.")
        v.addWidget(self._adim, 0, Qt.AlignHCenter)
        satir = QHBoxLayout()
        satir.setSpacing(8)
        satir.addStretch(1)
        self.b_bagla = Dugme("YouTube'u bağla", "birincil" if d.get("istemci_gizli_var") else "ikincil", "youtube", 40)
        self.b_bagla.setEnabled(bool(d.get("istemci_gizli_var")))
        self.b_bagla.setToolTip("" if d.get("istemci_gizli_var") else "Önce Google dosyasını seç.")
        self.b_bagla.clicked.connect(self._baglan_baslat)
        yardim = Dugme("Nereden alırım?", "hayalet", "circle-help", 40)
        yardim.clicked.connect(self._yardim)
        for b in (self.b_bagla, yardim):
            satir.addWidget(dugme_kilitle(b))
        satir.addStretch(1)
        v.addLayout(satir)
        v.addWidget(SinirKutusu("Test modunda bağlantı 7 günde bir yenilenir.", katlanir=False))
        return k

    def _yardim(self):
        kok = Path(__file__).resolve().parents[2] / "docs" / "SENIN_YAPACAKLARIN.md"
        metin = ("1) Google Cloud'da bir proje aç ve 'YouTube Data API v3'ü etkinleştir.\n2) 'Kimlik bilgileri' bölümünden 'OAuth istemci kimliği' (Masaüstü uygulaması) oluştur.\n"
                 "3) JSON dosyasını indir ve buradaki 'Google dosyasını seç' ile göster.")
        if kok.is_file():
            if Onay.sor(self, "Google dosyasını nereden alırım?", metin, "Kapat", "Ayrıntılı notu aç"):
                D.dosya_ac(kok)
        else:
            Onay.sor(self, "Google dosyasını nereden alırım?", metin, "Kapat", "Tamam")

    def _dosya_sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Google anahtar dosyasını seç", str(Path.home()), "JSON dosyası (*.json)")
        if not yol:
            return

        def ok(r):
            if r.get("ok"):
                self._adim.setText("Dosya kaydedildi ✓ Şimdi hesabını bağla.")
                self.b_bagla.setEnabled(True)
                self.b_bagla.setToolTip("")
                self.b_bagla.setProperty("tur", "birincil"); self.b_bagla.style().unpolish(self.b_bagla); self.b_bagla.style().polish(self.b_bagla)
            else:
                self._adim.setText(r.get("neden") or "Bu dosya Google anahtar dosyasına benzemiyor. Doğru JSON dosyasını seçtiğinden emin ol.")
        D.arka(Y.istemci_dosyasi_kaydet, yol, ok=ok, hata=lambda e: self._adim.setText(D.hata_metni(e)))

    def _baglan_baslat(self):
        if self._baglaniyor:
            return

        def ok(basladi):
            if not basladi:
                self._toast("hata", "Bağlantı başlatılamadı", "Önce Google dosyasını seçmelisin.")
                return
            self._baglaniyor = True
            self._bag_bekle()
            self._bg.start()
        D.arka(Y.baglan_baslat, ok=ok, hata=lambda e: self._toast("hata", "Bağlantı başlatılamadı", D.hata_metni(e)))

    def _bag_bekle(self):
        self._temizle(self.hesap_yer)
        k = QFrame()
        k.setObjectName("Bekle")
        k.setStyleSheet(f"QFrame#Bekle {{ background:{T.BILGI_SOLUK}; border:1px solid {T.rgba(T.BILGI, .4)}; border-radius:{T.R_GIRIS}px; }}")
        h = QHBoxLayout(k)
        h.setContentsMargins(16, 12, 16, 12)
        t = QLabel("Tarayıcıda izin ver, sonra buraya dön…")
        t.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent; border:none;")
        h.addWidget(t, 1)
        b = Dugme("Vazgeç", "ikincil", None, 36)
        b.clicked.connect(self._baglan_vazgec)
        h.addWidget(dugme_kilitle(b))
        self.hesap_yer.addWidget(k)

    def _baglan_vazgec(self):
        self._baglaniyor = False
        self._bg.stop()
        self.yukle()

    def _baglan_yokla(self):
        def ok(r):
            if not self._baglaniyor or r.get("calisiyor"):
                return
            self._baglaniyor = False
            self._bg.stop()
            if r.get("hata"):
                self._toast("hata", "YouTube bağlanamadı", f"{r['hata']} Tekrar dene; sürerse Google dosyasını yeniden seç.")
            else:
                self._toast("basari", "YouTube bağlandı", "Kanal bilgilerin birazdan görünecek.")
            self.veri = {}
            self.yukle()
        D.arka(Y.baglan_isi, ok=ok, hata=lambda e: None)

    def _baglantiyi_kes(self):
        if not Onay.sor(self, "Bağlantıyı kesmek istiyor musun?", "Bağlantı yalnız bu bilgisayardan kaldırılır. YouTube'daki videoların etkilenmez.", "Vazgeç", "Bağlantıyı kes", tehlikeli=True):
            return
        D.arka(Y.baglantiyi_kes, ok=lambda _: (self._toast("bilgi", "Bağlantı kesildi", "İstediğin zaman yeniden bağlayabilirsin."), self.yukle()),
               hata=lambda e: self._toast("hata", "Bağlantı kesilemedi", D.hata_metni(e)))

    def _kanal_ac(self):
        kid = (self.veri.get("kanal") or {}).get("kanal_id")
        if kid:
            QDesktopServices.openUrl(QUrl(f"https://www.youtube.com/channel/{kid}"))

    # ---- bölümler
    def _kuyruk_yaz(self, isler):
        kota = self.veri.get("kota") or {}
        dolu = (kota.get("kalan") if kota.get("kalan") is not None else 10_000) < 100
        self.kuyruk_k.baslik.setText(f"YÜKLEME KUYRUĞU ({len(isler)})")
        self.kuyruk.ata(isler, dolu, self._kota_saati(kota))

    def _kota_saati(self, kota):
        s = kota.get("sifirlanma")
        try:
            return datetime.fromisoformat(str(s)).strftime("%H:%M")
        except Exception:       # noqa
            return ""

    def _videolari_yaz(self):
        self._temizle(self.videolar_l)
        vl = self.veri.get("videolar") or []
        if not vl:
            self.videolar_l.addWidget(BosDurum("film", "Henüz video yok.", "Kanala video yüklenince burada görünür."))
            return
        dar = self.icerik_genislik() < 960
        for v in vl[:5]:
            self.videolar_l.addWidget(_VideoSatiri(v, dar))

    def _perf_yaz(self):
        perf = self.veri.get("perf") or {}
        vs = perf.get("videolar") or []
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Tüm videolar")
        for v in vs:
            self.combo.addItem((v.get("baslik") or "(başlıksız)")[:40])
        self.combo.setCurrentIndex(min(self._sec_video, self.combo.count() - 1))
        self.combo.blockSignals(False)
        self._grafik_yaz()

    def _video_degisti(self, i):
        self._sec_video = max(0, i)
        self._grafik_yaz()

    def _grafik_yaz(self):
        vs = (self.veri.get("perf") or {}).get("videolar") or []
        sec = vs if self._sec_video == 0 else vs[self._sec_video - 1:self._sec_video]
        toplam: dict = {}
        for v in sec:
            for s in v.get("saatlik") or []:
                toplam[s.get("t")] = toplam.get(s.get("t"), 0) + max(0, s.get("artis") or 0)
        seri = [toplam[k] for k in sorted(toplam, key=str)][-48:]
        self.grafik.setVisible(bool(seri))
        self.perf_bos.setVisible(not seri)
        self.grafik.ata(seri)

    def _kota_yaz(self):
        k = self.veri.get("kota") or {}
        sinir = k.get("sinir") or 10_000
        kul = k.get("kullanilan") or 0
        oran = min(1.0, kul / sinir)
        renk = T.UYARI if oran >= .8 else T.MARKA
        self.kota_dolu.setStyleSheet(f"background:{renk}; border-radius:4px;")
        self._kota_oran = oran
        self.kota_dolu.setGeometry(0, 0, max(6 if kul else 0, int(self.kota_cubuk.width() * oran)), 8)
        self.kota_et.setText(f"Bugün yaklaşık {Y.sayi(kul)} / {Y.sayi(sinir)} birim kullanıldı"
                             + (f" · sıfırlanma {self._kota_saati(k)}" if self._kota_saati(k) else ""))

    def _sinir_yaz(self):
        m = self.veri.get("sinirlar")
        if not m or self.sinir is not None:
            return
        self.sinir = SinirKutusu("Sınırlar", [m.get(k, "") for k in ("gizli_kilit", "kota", "token_7_gun", "analytics_gecikme", "otomatik_yok") if m.get(k)])
        self._yerlesim = None
        self._yerlestir()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._kota_yaz)

    # ------------------------------------------------------------ kuyruk eylemleri
    def _kuyruk_yokla(self):
        if self._kuyruk_okuyor or not self.veri:
            return
        self._kuyruk_okuyor = True

        def ok(isler):
            self._kuyruk_okuyor = False
            self.veri["kuyruk"] = isler
            self._kuyruk_yaz(isler)
        D.arka(Y.kuyruk_liste, ok=ok, hata=lambda e: setattr(self, "_kuyruk_okuyor", False))

    def _yokla_ayari(self):
        self._tk.setInterval(KUYRUK_MS if any(i.get("durum") == "yukleniyor" for i in self.veri.get("kuyruk") or []) else 5000)

    def _toast(self, tur, baslik, metin="", eylemler=None):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin, eylemler)

    def _kuyruk_eylem(self, ne, i):
        id_ = i["id"]

        def bitti(_=None):
            self._kuyruk_yokla()

        def hata(e):
            self._toast("hata", "İşlem yapılamadı", D.hata_metni(e))
        if ne == "yukle":
            self._yukle_dene(i)
        elif ne == "simdi" or ne == "devam":
            self._yukle_dene(i, onay_gerekmez=ne == "devam")
        elif ne == "durdur":
            D.arka(Y.yukle_durdur, id_, ok=bitti, hata=hata)
        elif ne == "zamanla" or ne == "yeni_saat":
            dlg = ZamanlaDiyalogu(self)
            if dlg.exec() == dlg.DialogCode.Accepted:
                D.arka(Y.zamanla, id_, dlg.saat_iso(), ok=bitti, hata=hata)
        elif ne == "zamani_kaldir":
            D.arka(Y.zamani_kaldir, id_, ok=bitti, hata=hata)
        elif ne == "cikar":
            if Onay.sor(self, "Kuyruktan çıkarılsın mı?", "Video YouTube'dan silinmez; yalnız bu listeden kalkar.", "Vazgeç", "Kuyruktan çıkar", tehlikeli=True):
                D.arka(Y.iptal, id_, ok=bitti, hata=hata)
        elif ne == "duzenle":
            self._duzenle(i)
        elif ne == "ac" and i.get("video_url"):
            QDesktopServices.openUrl(QUrl(i["video_url"]))

    def _yukle_dene(self, i, onay_gerekmez=False):
        g = i.get("gizlilik") or "private"
        if g != "private" and not onay_gerekmez and not i.get("gizlilik_onay"):
            ad = "Herkese açık" if g == "public" else "Listelenmemiş"
            if not Onay.sor(self, "Bu video herkese açık olacak" if g == "public" else "Bu video listelenmemiş olacak",
                            f"Yükleme bittiğinde video YouTube'da {ad} olarak görünür. Emin misin?", "Gizli bırak", f"Evet, {ad} yükle"):
                D.arka(Y.gizlilik_ayarla, i["id"], "private", ok=lambda _: self._kuyruk_yokla(), hata=lambda e: None)
                return

        def ok(r):
            if isinstance(r, dict) and not r.get("ok", True):
                self._toast("hata", "Yükleme başlamadı", r.get("neden") or "Bilinmeyen sorun. Tekrar dene.")
            self._kuyruk_yokla()
        D.arka(Y.yukle_baslat, i["id"], ok=ok, hata=lambda e: self._toast("hata", "Yükleme başlamadı", D.hata_metni(e)))

    def _duzenle(self, i=None, video=None, olay_klasoru=None):
        dlg = YuklemeDuzenleyici(self, video=video or "", olay_klasoru=olay_klasoru, is_=i)
        if dlg.exec() == dlg.DialogCode.Accepted and dlg.sonuc:
            self._toast("basari", dlg.sonuc["mesaj"], "")
            self._kuyruk_yokla()

    def _kesit_sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Yüklenecek kesiti seç", str(Path.home()), "Video (*.mp4 *.mov *.mkv)")
        if yol:
            self._duzenle(video=yol)

    # ------------------------------------------------------------ olaydan gelen istek
    def _istek_isle(self):
        """Olay Detay'daki [YouTube'a hazırla]: olayın seçilen dosyasıyla düzenleyici açılır (hiçbir şey yüklenmez)."""
        if self._istek is None:
            return
        olay, dosya = self._istek
        self._istek = None
        try:
            if isinstance(olay, (tuple, list)):
                tarih, no = olay
                olay = next((o for o in D.sv.olaylari_getir(tarih) if o.no == int(no)), None)
            klasor = Path(olay.klasor_yolu) if olay is not None else None
        except Exception:       # noqa
            klasor = None
        if klasor is None:
            return
        yol = Path(str(dosya)) if dosya and Path(str(dosya)).suffix else klasor / ("oto_edit.mp4" if dosya == "oto_edit" else "kesit.mp4")
        if not yol.is_file():
            self._toast("hata", "Video dosyası bulunamadı", f"{yol.name} bu olayın klasöründe yok. Önce kesit inmeli ya da oto edit hazırlanmalı.")
            return
        QTimer.singleShot(150, lambda: self._duzenle(video=str(yol), olay_klasoru=str(klasor)))
