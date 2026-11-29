"""Ayarlar sayfası (tasarım §9): 8 bölüm, sabit kaydetme çubuğu. pencere.py: AyarlarSayfasi(depo, pencere); ac(bolum=...).

Yayıncı ekle/çıkar anında uygulanır (ağ doğrulaması thread'de). Diğer her şey Kaydet ile yazılır (servis.ayarlari_kaydet).
Oturum açılışında başlatma: ~/.config/autostart/olay-ani.desktop (kur.py'nin yazdığı dosyanın aynısı, kur.py çalıştırılmaz).
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QGraphicsDropShadowEffect,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea, QPlainTextEdit, QSizePolicy, QSlider,
                               QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
from PySide6.QtGui import QColor

from arayuz import depo_f2 as D
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Segment
from arayuz.ortak.bilesenler2 import (AkisDuzeni, Anahtar, AyarBolumu, AyarSatiri, Cip, Dugme, HataPaneli, KisaEtiket, KopyalaAlani, Onay,
                                      avatar_pixmap, dugme_kilitle, etiket, ikon_dugme, temizle)
from arayuz.ortak.ikon import ikon, piksel
from arayuz import kesit_depo as KD
from arayuz.ekranlar.ayarlar_kesit import KesitAyarMixin
from arayuz.ekranlar.ayarlar_onizleme import OnizlemeAyarMixin
from arayuz.ortak.calisanlar import arka_plan, hata_metni
from olayani import youtube as YT, instagram as IG

BOLUMLER = [("yayincilar", "Yayıncılar", "users"), ("tespit", "Tespit", "flame"), ("kesit", "Kesit", "scissors"), ("onizleme", "Önizleme", "eye"), ("gorseller", "Görseller", "images"),
            ("bildirimler", "Bildirimler", "bell"), ("indirme", "İndirme klasörleri", "download"),
            ("youtube", "YouTube", "youtube"), ("instagram", "Instagram", "instagram"),
            ("baslangic", "Başlangıç", "power"), ("ag", "Ağ", "wifi"), ("tunel", "Webhook / Tünel", "link"), ("hatalar", "Hata logları", "alert-triangle")]
ESKI_ADLAR = {"webhook": "tunel", "tünel": "tunel", "esikler": "tespit", "gorsel": "gorseller"}
BASIT = ["esik_kat", "min_mesaj", "sogume_sn", "once_sn", "sonra_sn"]
PROXY_RE = re.compile(r"^https?://[A-Za-z0-9._-]+:\d{1,5}$")
BILDIRIM_ADLARI = [("ses", "Yeni an olunca ses çal", "Yeni bir an yakalanınca kısa bir ses duyulur."),
                   ("masaustu", "Masaüstü bildirimi göster", "Pencere kapalıyken de ekranın köşesinde haber verir."),
                   ("klip_sor", "Yeni klip bulununca sor", "İndirilenler klasörüne yeni klip inince hangi olaya ait olduğunu sorar."),
                   ("sessizlik_uyar", "Yayıncı sessizleşince uyar", "Canlı yayıncıdan 2 dakika mesaj gelmezse üstte uyarı çıkar.")]
BASLANGIC_ADLARI = [("oturumda_baslat", "Bilgisayar açılınca Olay Anı'nı başlat", "Arka planda, sistem tepsisinde açılır."),
                    ("dinlemeyi_baslat", "Açılınca dinlemeyi otomatik başlat", "Uygulama açılır açılmaz chat dinlemeye başlar."),
                    ("arka_planda", "Pencereyi kapatınca arka planda çalışsın", "Kapatınca uygulama tepsiye iner, dinleme sürer.")]


def _rgba_qcolor(s):
    a = [x.strip() for x in s[s.index("(") + 1:s.rindex(")")].split(",")]
    return QColor(int(a[0]), int(a[1]), int(a[2]), int(a[3]))



class _YayinciSatiri(QFrame):
    """Geniş: tek satır (avatar, ad, ayrıntılar). Dar (<900 px pencere): üstte ad, altta adres + çip + düğmeler."""
    def __init__(self):
        super().__init__()
        self._g = QGridLayout(self)
        self._g.setContentsMargins(0, 0, 0, 0)
        self._g.setHorizontalSpacing(12)
        self._g.setVerticalSpacing(2)
        self._dar = None
        self.setFixedHeight(56)

    def kur(self, av, ad, det, cikar, cikar_ikon, link):
        self._av, self._ad, self._det, self._cik, self._cik_i, self._link = av, ad, det, cikar, cikar_ikon, link
        cikar_ikon.setVisible(False)
        self._gerek = 32 + 12 + 100 + 12 + det.sizeHint().width()
        self._yerlestir(False)

    def _yerlestir(self, dar):
        if dar == self._dar: return
        self._dar = dar
        self._cik.setVisible(not dar); self._cik_i.setVisible(dar); self._link.setVisible(not dar)
        for w in (self._av, self._ad, self._det): self._g.removeWidget(w)
        if dar:
            self._g.addWidget(self._av, 0, 0, 2, 1, Qt.AlignVCenter)
            self._g.addWidget(self._ad, 0, 1, Qt.AlignBottom)
            self._g.addWidget(self._det, 1, 1, Qt.AlignTop)
            self._g.setColumnStretch(1, 1); self._g.setColumnStretch(2, 0)
            self.setFixedHeight(84)
        else:
            self._g.addWidget(self._av, 0, 0)
            self._g.addWidget(self._ad, 0, 1)
            self._g.addWidget(self._det, 0, 2)
            self._g.setColumnStretch(1, 1); self._g.setColumnStretch(2, 0)
            self.setFixedHeight(56)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._yerlestir(self.width() < self._gerek)

class _Not(QFrame):
    """Turuncu not / bilgi satırı."""

    def __init__(self, metin, ton="uyari"):
        super().__init__()
        zemin, cerceve, yazi = (T.UYARI_SOLUK, T.UYARI_CERCEVE, T.YAZI) if ton == "uyari" else (T.BILGI_SOLUK, "transparent", T.YAZI2)
        self.setObjectName("NotF2")
        self.setStyleSheet(f"QFrame#NotF2 {{ background:{zemin}; border:1px solid {cerceve}; border-radius:{T.R_GIRIS}px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)
        i = QLabel()
        i.setPixmap(piksel("alert-triangle" if ton == "uyari" else "info", 16, T.UYARI if ton == "uyari" else T.BILGI))
        i.setFixedSize(16, 16)
        i.setStyleSheet("background:transparent; border:none;")
        h.addWidget(i, 0, Qt.AlignmentFlag.AlignTop)
        l = QLabel(metin)
        l.setWordWrap(True)
        l.setStyleSheet(f"{T.tip_qss('kucuk')} color:{yazi}; background:transparent; border:none;")
        h.addWidget(l, 1)


class _HataEtiketi(QLabel):
    def __init__(self):
        super().__init__("")
        self.setWordWrap(True)
        self.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_CERCEVE}; background:transparent;")
        self.hide()

    def goster(self, m):
        self.setText("✕ " + m if m else "")
        self.setVisible(bool(m))


# --------------------------------------------------------------------------- eşik kontrolü
class EsikKontrol(QWidget):
    degisti = Signal()

    def __init__(self, bilgi, deger):
        super().__init__()
        self.b = bilgi
        self.tam = bilgi.tur == "int"
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        self.kay = None
        if bilgi.min is not None and bilgi.max is not None and bilgi.tur in ("int", "float"):
            self.kay = QSlider(Qt.Orientation.Horizontal)
            self.kay.setFixedWidth(220)
            self.kay.setMinimumHeight(24)
            self.kay.setRange(0, 1000)
            self.kay.setStyleSheet(
                f"QSlider::groove:horizontal {{ height:6px; background:{T.CIZGI_GUCLU}; border-radius:3px; }}"
                f"QSlider::sub-page:horizontal {{ background:{T.SARI}; border-radius:3px; }}"
                f"QSlider::handle:horizontal {{ width:18px; height:18px; margin:-7px 0; border-radius:10px; background:#fff; border:2px solid {T.SARI}; }}"
                f"QSlider:focus {{ border:1px solid {T.SARI}; }}")
            h.addWidget(self.kay)
        if self.tam:
            self.sp = QSpinBox()
            self.sp.setRange(int(bilgi.min if bilgi.min is not None else 0), int(bilgi.max if bilgi.max is not None else 100000))
        else:
            self.sp = QDoubleSpinBox()
            self.sp.setDecimals(2)
            self.sp.setSingleStep(0.1)
            self.sp.setRange(float(bilgi.min if bilgi.min is not None else 0), float(bilgi.max if bilgi.max is not None else 100000))
            self.sp.setLocale(self.locale())
        self.sp.setFixedWidth(96)
        self.sp.setMinimumHeight(36)
        self.sp.setValue(deger)
        self.sp.setAccessibleName(bilgi.ad)
        h.addWidget(self.sp)
        self.birim = QLabel(bilgi.birim or "")
        self.birim.setMinimumWidth(self.fontMetrics().horizontalAdvance("msj/sn ") + 4)
        self.birim.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        h.addWidget(self.birim)
        self.sifirla = ikon_dugme("rotate-ccw", "Varsayılana dön", "hayalet", 36)
        self.sifirla.clicked.connect(lambda: self.ata(bilgi.varsayilan))
        h.addWidget(self.sifirla)
        self._ic = False
        if self.kay:
            self.kay.valueChanged.connect(self._kaydirildi)
        self.sp.valueChanged.connect(self._yazildi)
        self._esitle()

    def deger(self):
        return self.sp.value()

    def ata(self, v):
        self.sp.setValue(int(v) if self.tam else float(v))

    def _esitle(self):
        if self.kay is not None:
            self._ic = True
            mn, mx = float(self.b.min), float(self.b.max)
            self.kay.setValue(int(round((self.sp.value() - mn) / (mx - mn) * 1000)) if mx > mn else 0)
            self._ic = False
        self.sifirla.setVisible(self.sp.value() != self.b.varsayilan)

    def _kaydirildi(self, v):
        if self._ic:
            return
        mn, mx = float(self.b.min), float(self.b.max)
        x = mn + (mx - mn) * v / 1000
        self.sp.blockSignals(True)
        self.sp.setValue(int(round(x)) if self.tam else round(x, 2))
        self.sp.blockSignals(False)
        self._esitle()
        self.degisti.emit()

    def _yazildi(self, _):
        self._esitle()
        self.degisti.emit()


class _NickOnizleme(QFrame):
    """Yorum görselinin nick biçimi için canlı örnek (maskeli / gerçek)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(120)
        self.setObjectName("NickOnizleme")
        self.setStyleSheet(f"QFrame#NickOnizleme {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)
        v.addWidget(etiket("ÖNİZLEME", "mikro", T.YAZI3))
        self.l1 = QLabel()
        self.l2 = QLabel()
        for l in (self.l1, self.l2):
            l.setTextFormat(Qt.TextFormat.RichText)
            l.setStyleSheet("background:rgba(0,0,0,150); border-radius:8px; padding:6px 12px; font-size:15px;")
            l.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            v.addWidget(l, 0, Qt.AlignmentFlag.AlignLeft)
        self.ata(True)

    def ata(self, maskeli):
        n1, n2 = ("k***23", "a***07") if maskeli else ("kerem23", "ayse07")
        self.l1.setText(f"<span style='color:#FF6B8A;font-weight:700'>{n1}</span><span style='color:#fff'>: oha</span>")
        self.l2.setText(f"<span style='color:#4DA3FF;font-weight:700'>{n2}</span><span style='color:#fff'>: ahahaha 😂</span>")


# --------------------------------------------------------------------------- sayfa
class AyarlarSayfasi(KesitAyarMixin, OnizlemeAyarMixin, QWidget):
    def __init__(self, depo=None, pencere=None):
        super().__init__()
        self.depo, self.pencere = depo, pencere
        self.kayitli: dict = {}
        self.alanlar: dict = {}          # anahtar -> (getter, setter, AyarSatiri|None)
        self.yay_bilgi: dict = {}
        self.yay_durum: dict = {}        # slug -> "ok" | "yok"
        self._yukleniyor = False
        self._kaydediliyor = False
        self._onizle_t = QTimer(self)
        self._onizle_t.setSingleShot(True)
        self._onizle_t.setInterval(700)
        self._onizle_t.timeout.connect(self._onizleme_hesapla)
        self._tunel_t = QTimer(self)
        self._tunel_t.setInterval(3000)
        self._tunel_t.timeout.connect(self._tunel_yokla)
        self._hata_log_t = QTimer(self); self._hata_log_t.setInterval(2000); self._hata_log_t.timeout.connect(self._hata_log_yenile)
        self._hata_log_imza = None
        self.setObjectName("AyarlarSayfasi")
        self._kur()
        QShortcut(QKeySequence("Ctrl+S"), self, self.kaydet, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------ sayfa kancaları
    def baslik(self):
        return "Ayarlar"

    def yol(self):
        return []

    def ac(self, bolum=None, **kw):
        if bolum:
            self.git(ESKI_ADLAR.get(bolum, bolum))
        if not self.kayitli or not self.degisiklik_var():
            self.yukle()

    def gorundu(self):
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if getattr(self, "_aktif", "") == "tunel":
            self._tunel_t.start()
            self._tunel_yokla()
        if getattr(self, "_aktif", "") == "ag":
            self._ag_ilk()
        if getattr(self, "_aktif", "") == "hatalar":
            self._hata_log_t.start(); self._hata_log_yenile(force=True)

    def gizlendi(self):
        self._tunel_t.stop()
        self._hata_log_t.stop()
        if self.degisiklik_var() and self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast("uyari", "Ayarlarda kaydedilmemiş değişiklik var", "Kaydetmek için Ayarlar'a dön.",
                               [("Ayarlar'a dön", lambda: self.pencere.gezin("ayarlar"))])

    def kaydedilmemis(self) -> bool:
        return self.degisiklik_var()

    # ------------------------------------------------------------ dar mod
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not hasattr(self, "_boyut_t"):                # birleştirilmiş, hafif: yalnız sol menü kipi değişir
            self._boyut_t = QTimer(self); self._boyut_t.setSingleShot(True); self._boyut_t.setInterval(30); self._boyut_t.timeout.connect(self._nav_kipi)
        self._boyut_t.start()

    def _nav_kipi(self):
        """Dar alanda (<900 px) sol bölüm menüsü yalnız simgeye iner (ad ipucunda)."""
        dar = self.width() < 900
        if not hasattr(self, "_nav_kutu") or dar == self._nav_dar: return
        self._nav_dar = dar
        self._nav_kutu.setFixedWidth(48 if dar else 200)
        for slug, ad, ik in BOLUMLER:
            b = self.nav[slug]; b.setText("" if dar else "  " + ad)

    # ------------------------------------------------------------ iskelet
    def _kur(self):
        kok = QVBoxLayout(self)
        kok.setContentsMargins(24, 24, 24, 0)
        kok.setSpacing(0)
        ana = QHBoxLayout()
        ana.setSpacing(24)
        kok.addLayout(ana, 1)
        # sol alt menü
        sol = QFrame()
        self._nav_kutu = sol; self._nav_dar = None
        sol.setFixedWidth(200)
        sv = QVBoxLayout(sol)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(4)
        self.nav = {}
        for slug, ad, ik in BOLUMLER:
            b = QPushButton("  " + ad)
            b.setToolTip(ad)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setFixedHeight(40)
            b.setIcon(ikon(ik, 18, T.YAZI2))
            b.setStyleSheet(f"QPushButton {{ text-align:left; padding:0 14px; border:none; border-radius:{T.R_GIRIS}px; "
                            f"color:{T.YAZI2}; font-weight:600; background:transparent; }}"
                            f"QPushButton:hover {{ background:{T.HOVER}; color:{T.YAZI}; }}"
                            f"QPushButton:checked {{ background:{T.SECILI_RGBA}; color:{T.YAZI}; border-left:3px solid {T.MARKA}; "
                            f"border-radius:0px; }}"
                            f"QPushButton:focus {{ border:2px solid {T.SARI}; }}")
            b.clicked.connect(lambda _=False, s=slug: self.git(s))
            sv.addWidget(b)
            self.nav[slug] = b
        sv.addStretch()
        ana.addWidget(sol)
        # sağ: bölümler
        self.yigin = QStackedWidget()
        ana.addWidget(self.yigin, 1)
        self.sayfa = {}
        for slug, ad, ik in BOLUMLER:
            k = QScrollArea()
            k.setWidgetResizable(True)
            k.setFrameShape(QFrame.Shape.NoFrame)
            k.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            ic = QWidget()
            ic.setStyleSheet("background:transparent;")
            ic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)      # dar pencerede yatay taşma/kaydırma yok
            lay = QHBoxLayout(ic)
            lay.setContentsMargins(0, 0, 8, 24)
            govde = QWidget()
            govde.setMaximumWidth(960)
            govde.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            gl = QVBoxLayout(govde)
            gl.setContentsMargins(0, 0, 0, 0)
            gl.setSpacing(16)
            lay.addWidget(govde, 1)
            lay.addStretch(0)
            k.setWidget(ic)
            self.yigin.addWidget(k)
            self.sayfa[slug] = gl
        # kaydetme çubuğu
        self.cubuk = QFrame()
        self.cubuk.setObjectName("KayitCubugu")
        self.cubuk.setFixedHeight(56)
        self.cubuk.setStyleSheet(f"QFrame#KayitCubugu {{ background:{T.YUKSELTILMIS}; border-top:1px solid {T.CIZGI_GUCLU}; }}")
        ch = QHBoxLayout(self.cubuk)
        ch.setContentsMargins(24, 0, 24, 0)
        ch.setSpacing(8)
        nk = QLabel()
        nk.setFixedSize(8, 8)
        nk.setStyleSheet(f"background:{T.SARI}; border-radius:4px;")
        ch.addWidget(nk)
        self.cubuk_yazi = QLabel("Kaydedilmemiş değişikliklerin var")
        self.cubuk_yazi.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent;")
        ch.addWidget(self.cubuk_yazi)
        ch.addStretch()
        self.b_vazgec = dugme_kilitle(Dugme("Vazgeç", "ikincil", None, 40))
        self.b_vazgec.clicked.connect(self.vazgec)
        self.b_kaydet = dugme_kilitle(Dugme("Kaydet", "birincil", "check", 40))
        self.b_kaydet.setToolTip("Ctrl+S")
        self.b_kaydet.clicked.connect(self.kaydet)
        ch.addWidget(self.b_vazgec)
        ch.addWidget(self.b_kaydet)
        kok.addWidget(self.cubuk)
        self.cubuk.hide()
        # bölümleri kur
        self._yayincilar_kur()
        self._tespit_kur()
        self._kesit_kur()
        self._onizleme_kur()
        self._gorsel_kur()
        self._bildirim_kur()
        self._indirme_kur()
        self._baslangic_kur()
        self._ag_kur()
        self._tunel_kur()
        self._youtube_kur()
        self._instagram_kur()
        self._hata_log_kur()
        for gl in self.sayfa.values():
            gl.addStretch(1)
        self.git("yayincilar")

    def git(self, slug):
        if slug not in self.nav:
            slug = "yayincilar"
        self._aktif = slug
        for s, b in self.nav.items():
            b.setChecked(s == slug)
            b.setIcon(ikon(next(i for k, _, i in BOLUMLER if k == s), 18, T.YAZI if s == slug else T.YAZI2))
        self.yigin.setCurrentIndex([s for s, _, _ in BOLUMLER].index(slug))
        if slug == "tunel" and self.isVisible():
            self._tunel_t.start()
            self._tunel_yokla()
        else:
            self._tunel_t.stop()
        if slug == "ag" and self.isVisible():
            self._ag_ilk()
        if slug == "hatalar" and self.isVisible():
            self._hata_log_t.start(); self._hata_log_yenile(force=True)
        else:
            self._hata_log_t.stop()
        if slug == "onizleme" and self.isVisible():
            self._onz_yenile()
        if slug == "youtube": self._youtube_durum_yaz()
        if slug == "instagram": self._instagram_durum_yaz()

    def _youtube_kur(self):
        gl = self.sayfa["youtube"]
        k = AyarBolumu("YouTube", "Google hesabını bağla ve kesitlerin otomatik yükleme tercihlerini buradan yönet.")
        self.yt_durum = etiket("Bağlantı durumu okunuyor…", "govde", T.YAZI2)
        k.ekle(self.yt_durum)
        sat = QHBoxLayout(); self.yt_baglan = Dugme("Google hesabını bağla", "birincil", "link", 36); self.yt_baglan.clicked.connect(self._youtube_baglan); sat.addWidget(self.yt_baglan)
        self.yt_yenile = Dugme("Durumu yenile", "ikincil", "refresh-cw", 36); self.yt_yenile.clicked.connect(self._youtube_durum_yaz); sat.addWidget(self.yt_yenile); sat.addStretch(1)
        row = QWidget(); row.setLayout(sat); k.ekle(row)
        self.yt_auto = QCheckBox("Kesit hazır olunca otomatik yükle"); self.yt_auto.setChecked(bool(YT.ayarlari_oku().get("otomatik"))); self.yt_auto.toggled.connect(self._youtube_otomatik); k.ekle(self.yt_auto)
        self.yt_gor = QComboBox()
        for label, value in (("Gizli", "private"), ("Liste dışı", "unlisted"), ("Herkese açık", "public")): self.yt_gor.addItem(label, value)
        self.yt_gor.setCurrentIndex(max(0, self.yt_gor.findData(YT.ayarlari_oku().get("otomatik_gorunurluk", "private"))))
        self.yt_gor.currentIndexChanged.connect(self._youtube_gorunurluk)
        k.satir("Otomatik yükleme görünürlüğü", "Otomatik yüklenecek kesitlerin varsayılan görünürlüğü.", self.yt_gor)
        gl.addWidget(k)

    def _youtube_durum_yaz(self):
        bagli = YT.bagli_mi()
        self.yt_durum.setText("Google hesabı bağlı · YouTube yükleme hazır" if bagli else "Google hesabı bağlı değil · bağlamak için OAuth masaüstü istemci JSON dosyası gerekir.")
        self.yt_baglan.metin_ata("Hesap izinlerini yenile" if bagli else "Google hesabını bağla")
        self.yt_auto.blockSignals(True); self.yt_auto.setChecked(bool(YT.ayarlari_oku().get("otomatik"))); self.yt_auto.blockSignals(False)
        self.yt_gor.blockSignals(True); self.yt_gor.setCurrentIndex(max(0, self.yt_gor.findData(YT.ayarlari_oku().get("otomatik_gorunurluk", "private")))); self.yt_gor.blockSignals(False)

    def _youtube_baglan(self):
        prefs = YT.ayarlari_oku(); path = prefs.get("client_secret", "")
        if not path or not Path(path).is_file():
            path, _ = QFileDialog.getOpenFileName(self, "Google OAuth masaüstü istemci JSON dosyasını seç", "", "JSON (*.json)")
            if not path: return
            YT.ayarlari_yaz(client_secret=path)
        self.yt_baglan.setEnabled(False); self.yt_baglan.metin_ata("Google'a bağlanıyor…")
        def ok(_): self.yt_baglan.setEnabled(True); self._youtube_durum_yaz(); self._youtube_sayfa_guncelle()
        def err(e): self.yt_baglan.setEnabled(True); self.yt_baglan.metin_ata("Google hesabını bağla"); self.yt_durum.setText(hata_metni(e))
        arka_plan(YT.baglan, ok=ok, hata=err)

    def _youtube_otomatik(self, enabled):
        YT.ayarlari_yaz(otomatik=bool(enabled), otomatik_baslangic=time.time() + 1 if enabled else 0)

        self._youtube_sayfa_guncelle()

    def _youtube_gorunurluk(self, *_):
        YT.ayarlari_yaz(otomatik_gorunurluk=self.yt_gor.currentData())
        self._youtube_sayfa_guncelle()

    def _youtube_sayfa_guncelle(self):
        sayfa = getattr(self.pencere, "sayfalar", {}).get("youtube") if self.pencere else None
        if sayfa:
            sayfa._otomatik = YT.ayarlari_oku()
            sayfa.auto.blockSignals(True); sayfa.auto.setChecked(bool(sayfa._otomatik.get("otomatik"))); sayfa.auto.blockSignals(False)
            sayfa._baglanti_yaz(); sayfa.yenile()

    def _instagram_kur(self):
        gl = self.sayfa["instagram"]
        k = AyarBolumu("Instagram Reels", "Meta bağlantısını, profesyonel Instagram hesabını ve Facebook Sayfası seçimini yönet.")
        self.ig_durum = etiket("Instagram hesabı durumu okunuyor…", "govde", T.YAZI2); k.ekle(self.ig_durum)
        row = QHBoxLayout(); self.ig_meta = Dugme("Meta ayarları", "ikincil", "settings", 36); self.ig_meta.clicked.connect(self._instagram_meta); row.addWidget(self.ig_meta)
        self.ig_baglan = Dugme("Instagram hesabını bağla", "birincil", "link", 36); self.ig_baglan.clicked.connect(self._instagram_baglan); row.addWidget(self.ig_baglan)
        self.ig_yenile = Dugme("Durumu yenile", "ikincil", "refresh-cw", 36); self.ig_yenile.clicked.connect(self._instagram_durum_yaz); row.addWidget(self.ig_yenile); row.addStretch(1)
        row_w = QWidget(); row_w.setLayout(row); k.ekle(row_w)
        self.ig_hesap = QComboBox(); self.ig_hesap.currentIndexChanged.connect(self._instagram_hesap_sec); k.satir("Instagram profesyonel hesabı", "Bağlı Facebook Sayfasına ait yayın hesabını seç.", self.ig_hesap)
        notu = etiket("Instagram Graph API için profesyonel hesap, bağlı Facebook Sayfası ve Meta izinleri gerekir.", "kucuk", T.YAZI3); notu.setWordWrap(True); k.ekle(notu)
        gl.addWidget(k)
        self._instagram_durum_yaz()

    def _instagram_durum_yaz(self):
        data = IG.hesap(); accounts = data.get("accounts", [])
        self.ig_hesap.blockSignals(True); self.ig_hesap.clear()
        if accounts:
            self.ig_hesap.addItem("Instagram hesabı seç…", None)
            for x in accounts: self.ig_hesap.addItem("@" + (x.get("username") or x.get("page_name") or "Instagram"), x.get("instagram_user_id"))
            current = data.get("instagram_user_id"); ix = self.ig_hesap.findData(current)
            if ix >= 0: self.ig_hesap.setCurrentIndex(ix)
            self.ig_hesap.setEnabled(True)
        else: self.ig_hesap.addItem("Bağlı hesap yok", None); self.ig_hesap.setEnabled(False)
        self.ig_hesap.blockSignals(False)
        if IG.bagli_mi():
            self.ig_durum.setText("@" + (data.get("username") or "Instagram") + " · " + str(data.get("page_name", "Facebook Sayfası"))); self.ig_baglan.metin_ata("Hesapları yeniden bağla")
        else:
            self.ig_durum.setText("Instagram hesabı bağlı değil" if not accounts else "Bir Instagram hesabı seçilmeli"); self.ig_baglan.metin_ata("Instagram hesabını bağla")

    def _instagram_meta(self):
        from arayuz.ekranlar.instagram import MetaAyarDialog
        if MetaAyarDialog(self).exec(): self.ig_durum.setText("Meta ayarları kaydedildi.")

    def _instagram_baglan(self):
        if not IG.ayarlari_oku().get("app_id") or not IG.ayarlari_oku().get("app_secret"):
            self._instagram_meta()
            if not IG.ayarlari_oku().get("app_id"): return
        self.ig_baglan.setEnabled(False); self.ig_baglan.metin_ata("Instagram’a bağlanıyor…")
        def ok(_):
            self.ig_baglan.setEnabled(True); self._instagram_durum_yaz()
            sayfa = getattr(self.pencere, "sayfalar", {}).get("instagram") if self.pencere else None
            if sayfa: sayfa._baglanti_yaz(); sayfa.yenile()
        def err(e): self.ig_baglan.setEnabled(True); self.ig_baglan.metin_ata("Instagram hesabını bağla"); self.ig_durum.setText(hata_metni(e))
        arka_plan(IG.baglan, ok=ok, hata=err)

    def _instagram_hesap_sec(self, ix):
        igid = self.ig_hesap.itemData(ix)
        if igid:
            try: IG.hesap_sec(igid); self._instagram_durum_yaz()
            except Exception as e: self.ig_durum.setText(str(e))

    def _hata_log_kur(self):
        gl = self.sayfa["hatalar"]
        gl.addWidget(etiket("Hata logları", "baslik2"))
        aciklama = etiket("Uygulamanın yakaladığı Python, Qt ve arka plan işi hataları burada anlık görünür. Kayıtlar logs klasöründe döndürmeli olarak saklanır.", "govde", T.YAZI2)
        aciklama.setWordWrap(True); gl.addWidget(aciklama)
        satir = QHBoxLayout(); self.hata_log_durum = etiket("Kayıtlar okunuyor…", "kucuk", T.YAZI2); satir.addWidget(self.hata_log_durum, 1)
        self.hata_log_yenile = Dugme("Yenile", "ikincil", "refresh-cw", 36); self.hata_log_yenile.clicked.connect(lambda: self._hata_log_yenile(force=True)); satir.addWidget(self.hata_log_yenile)
        self.hata_log_kopyala = Dugme("Tümünü kopyala", "birincil", "copy", 36); self.hata_log_kopyala.clicked.connect(self._hata_log_kopyala); satir.addWidget(self.hata_log_kopyala)
        gl.addLayout(satir)
        self.hata_log_view = QPlainTextEdit(); self.hata_log_view.setReadOnly(True); self.hata_log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.hata_log_view.setPlaceholderText("Henüz hata kaydı yok."); self.hata_log_view.setMinimumHeight(480); self.hata_log_view.setMaximumBlockCount(2500)
        gl.addWidget(self.hata_log_view)

    def _hata_log_yenile(self, force=False):
        from olayani import hata_log as HL
        ana = HL.dosya_yolu(); yollar = [Path(str(ana) + f".{i}") for i in range(5, 0, -1)] + [ana]
        imza = []
        for yol in yollar:
            try:
                s = yol.stat(); imza.append((str(yol), s.st_size, s.st_mtime_ns))
            except OSError:
                imza.append((str(yol), 0, 0))
        imza = tuple(imza)
        if not force and imza == self._hata_log_imza: return
        self._hata_log_imza = imza
        tam = HL.tumunu_oku(); satirlar = tam.splitlines(); gorunen = "\n".join(satirlar[-2500:])
        imlec = self.hata_log_view.verticalScrollBar(); alta_yakin = imlec.value() >= imlec.maximum() - 2
        yeni = gorunen or "Henüz hata kaydı yok. Hatalar oluştuğunda bu alan kendiliğinden güncellenir."
        if self.hata_log_view.toPlainText() != yeni:
            self.hata_log_view.setPlainText(yeni)
            if alta_yakin: imlec.setValue(imlec.maximum())
        if satirlar:
            self.hata_log_durum.setText(f"{len(satirlar):,} satır · en yeni {min(len(satirlar), 2500):,} satır ekranda · {ana}")
        else:
            self.hata_log_durum.setText("Henüz hata kaydı yok · kayıt dosyası hazır")
        self.hata_log_kopyala.setEnabled(bool(tam))

    def _hata_log_kopyala(self):
        from olayani import hata_log as HL
        metin = HL.tumunu_oku()
        if not metin:
            self.hata_log_durum.setText("Kopyalanacak hata kaydı yok."); return
        QApplication.clipboard().setText(metin)
        self.hata_log_durum.setText(f"{len(metin.splitlines()):,} satır panoya kopyalandı.")

    def _toast(self, tur, baslik, metin="", eylemler=None):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin, eylemler)

    def _alan(self, anahtar, getter, setter, satir=None):
        self.alanlar[anahtar] = (getter, setter, satir)

    # ------------------------------------------------------------ yükleme / değişiklik
    def yukle(self):
        if self._yukleniyor:
            return
        self._yukleniyor = True

        def is_():
            a = D.ayarlari_oku()
            try:
                kes = KD.kesit_ayarlari()
            except Exception:       # noqa
                kes = None
            try:
                onz = D.sv.onizleme_ayar_oku()
            except Exception:       # noqa
                onz = None
            return a, D.yayin_bilgisi(), D.otomatik_baslat_acik(), kes, onz

        D.arka(is_, ok=self._yuklendi, hata=self._yukleme_hatasi)

    def _yukleme_hatasi(self, e):
        self._yukleniyor = False
        self._toast("hata", "Ayarlar okunamadı", D.hata_metni(e))

    def _yuklendi(self, sonuc):
        self._yukleniyor = False
        a, yb, oto, kes, onz = sonuc
        self.yay_bilgi = yb
        bas = dict(a.baslangic or {})
        bas["oturumda_baslat"] = bool(oto)
        self.kayitli = {"proxy_kullan": bool(a.proxy_kullan), "proxy": a.proxy or "", "proxy_otomatik": bool(getattr(a, "proxy_otomatik", True)),
                        "proxy_port": int(getattr(a, "proxy_port", 1080) or 1080), "gorsel_nick": a.gorsel_nick,
                        "indirme": list(a.indirme_klasorleri or [])}
        for k, v in (a.tespit or {}).items():
            self.kayitli["tespit." + k] = v
        for k in [x[0] for x in BILDIRIM_ADLARI]:
            self.kayitli["bildirim." + k] = bool((a.bildirim or {}).get(k, True))
        for k in [x[0] for x in BASLANGIC_ADLARI]:
            self.kayitli["baslangic." + k] = bool(bas.get(k, False))
        self._kesit_yuklendi(kes, list(a.yayincilar))
        self._onizleme_yuklendi(onz)
        self._yayinci_listesi_yaz(a.yayincilar)
        self.vazgec(sessiz=True)
        if kes is not None:
            self._kesit_sonrasi()
        self._onizleme_sonrasi()

    def _deger(self, anahtar):
        g = self.alanlar.get(anahtar)
        return g[0]() if g else None

    def degisenler(self) -> list[str]:
        d = []
        for k, (g, s, satir) in self.alanlar.items():
            if k in self.kayitli:
                try:
                    if g() != self.kayitli[k]:
                        d.append(k)
                except RuntimeError:
                    pass
        return d

    def degisiklik_var(self) -> bool:
        return bool(self.degisenler())

    def _kontrol(self, *_):
        d = set(self.degisenler())
        for k, (g, s, satir) in self.alanlar.items():
            if satir is not None:
                satir.degisti(k in d)
        self.cubuk.setVisible(bool(d))
        if any(k.startswith("tespit.") for k in d):
            self._tespit_dogrula()
            self._onizle_t.start()
        else:
            self._onizleme_yazi.setText("")
            self._onizleme_yazi.hide()
        self._proxy_dogrula()
        if self._kesit_kontrol() is False:
            self.b_kaydet.setEnabled(False)
        if self._onizleme_kontrol() is False:
            self.b_kaydet.setEnabled(False)

    def vazgec(self, sessiz=False):
        for k, (g, s, satir) in self.alanlar.items():
            if k in self.kayitli:
                s(self.kayitli[k])
        self._indirme_yaz()
        self._kontrol()
        if not sessiz:
            self._toast("bilgi", "Değişiklikler geri alındı")

    # ------------------------------------------------------------ 1) yayıncılar
    def _yayincilar_kur(self):
        gl = self.sayfa["yayincilar"]
        self.yay_kart = AyarBolumu("Yayıncılar", "Chat'i dinlenecek Kick yayıncıları. Ekleme ve çıkarma hemen uygulanır.")
        self.yay_liste = QVBoxLayout()
        self.yay_liste.setSpacing(0)
        self.yay_kart.layout_().addLayout(self.yay_liste)
        self.yay_kart.layout_().addSpacing(8)
        ekle = QHBoxLayout()
        ekle.setSpacing(8)
        self.yay_giris = QLineEdit()
        self.yay_giris.setPlaceholderText("kick.com/kullanıcı veya ad")
        self.yay_giris.setMinimumHeight(40)
        self.yay_giris.returnPressed.connect(self._yayinci_ekle)
        ekle.addWidget(self.yay_giris, 1)
        self.yay_ekle_d = dugme_kilitle(Dugme("Ekle", "birincil", "plus", 40))
        self.yay_ekle_d.clicked.connect(self._yayinci_ekle)
        ekle.addWidget(self.yay_ekle_d)
        self.yay_kart.layout_().addLayout(ekle)
        self.yay_hata = _HataEtiketi()
        self.yay_kart.layout_().addWidget(self.yay_hata)
        self.yay_kart.layout_().addSpacing(8)
        gl.addWidget(self.yay_kart)

    def _yayinci_listesi_yaz(self, liste):
        self._yay_slug = list(liste)
        temizle(self.yay_liste)
        if not liste:
            self.yay_liste.addWidget(etiket("Henüz yayıncı eklemedin. Aşağıdan ekle.", "govde", T.YAZI2))
        for slug in liste:
            self.yay_liste.addWidget(self._yayinci_satiri(slug, len(liste) == 1))
        self._kesit_yayincilar_yaz(list(liste))

    def _yayinci_satiri(self, slug, tek):
        f = _YayinciSatiri()
        f.setObjectName("YayRow")
        f.setStyleSheet(f"QFrame#YayRow {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
        av = QLabel()
        av.setPixmap(avatar_pixmap(slug, 32))
        av.setFixedSize(32, 32)
        av.setStyleSheet("border:none;")
        ad = KisaEtiket(B.gosterim_adi(slug))
        ad.setMinimumWidth(100)
        ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; border:none;")
        det = QWidget()
        h = QHBoxLayout(det)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        link = QLabel(f"kick.com/{slug}")
        link.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2}; border:none;")
        link.setMinimumWidth(link.fontMetrics().horizontalAdvance(link.text()) + 6)
        h.addWidget(link)
        h.addStretch(1)
        b = self.yay_bilgi.get(slug)
        durum = self.yay_durum.get(slug) or ("ok" if b is not None else "?")
        if durum == "ok":
            c = Cip("Kick ✓ doğrulandı", "canli")
        elif durum == "yok":
            c = Cip("Kick'te bulunamadı", "hata", "x-circle")
        else:
            c = Cip("Doğrulanmadı", "gri")
        h.addWidget(c)
        if b is not None and b.canli:
            h.addWidget(Cip("CANLI", "canli"))
        d = ikon_dugme("refresh-cw", "Yeniden doğrula")
        d.clicked.connect(lambda: self._yayinci_dogrula(slug, d))
        h.addWidget(d)
        c2 = Dugme("Çıkar", "tehlike", "trash-2", 36)
        c2.clicked.connect(lambda: self._yayinci_cikar(slug))
        if tek:
            c2.setEnabled(False)
            c2.setToolTip("En az bir yayıncı kalmalı.")
        else:
            c2.setToolTip(f"{B.gosterim_adi(slug)} listeden çıkarılsın")
        h.addWidget(dugme_kilitle(c2))
        c3 = Dugme("", "tehlike", "trash-2", 36, ipucu=f"{B.gosterim_adi(slug)} listeden çıkar")
        c3.clicked.connect(lambda: self._yayinci_cikar(slug))
        c3.setEnabled(not tek)
        h.addWidget(c3)
        h.setSpacing(8)
        ad.setToolTip(f"kick.com/{slug}")
        f.kur(av, ad, det, c2, c3, link)
        return f

    def _yayinci_ekle(self):
        ad = self.yay_giris.text().strip()
        if not ad:
            self.yay_hata.goster("Bir kullanıcı adı yaz.")
            return
        self.yay_hata.goster("")
        self.yay_ekle_d.yukleniyor(True)
        self.yay_giris.setEnabled(False)
        self.yay_ekle_d.setText("Kick'te aranıyor…")

        def ok(sonuc):
            dog, _ = sonuc
            self.yay_ekle_d.yukleniyor(False)
            self.yay_ekle_d.setText("Ekle")
            self.yay_giris.setEnabled(True)
            self.yay_giris.clear()
            self.yay_durum[dog.ad] = "ok"
            self._toast("basari", f"{B.gosterim_adi(dog.kullanici_adi or dog.ad)} bulundu ve eklendi")
            self._liste_yenile()
            if self.depo is not None and hasattr(self.depo, "yayinci_listesi_yenile"):
                self.depo.yayinci_listesi_yenile()

        def hata(e):
            self.yay_ekle_d.yukleniyor(False)
            self.yay_ekle_d.setText("Ekle")
            self.yay_giris.setEnabled(True)
            self.yay_hata.goster(D.hata_metni(e))
        D.arka(D.yayinci_ekle, ad, ok=ok, hata=hata)

    def _yayinci_cikar(self, slug):
        if not Onay.sor(self, f"{B.gosterim_adi(slug)} listeden çıkarılsın?", "Eski kayıtları silinmez.", "Vazgeç", "Çıkar", True):
            return

        def ok(_):
            self._toast("bilgi", f"{B.gosterim_adi(slug)} listeden çıkarıldı")
            self._liste_yenile()
            if self.depo is not None and hasattr(self.depo, "yayinci_listesi_yenile"):
                self.depo.yayinci_listesi_yenile()
        D.arka(D.yayinci_cikar, slug, ok=ok, hata=lambda e: self._toast("hata", "Çıkarılamadı", D.hata_metni(e)))

    def _yayinci_dogrula(self, slug, dugme):
        dugme.yukleniyor(True)

        def ok(r):
            self.yay_durum[slug] = "ok" if r.bulundu else "yok"
            self._yayinci_listesi_yaz(self._yay_slug)

        def hata(e):
            dugme.yukleniyor(False)
            self._toast("hata", "Doğrulanamadı", D.hata_metni(e))
        D.arka(D.yayinci_dogrula, slug, ok=ok, hata=hata)

    def _liste_yenile(self):
        def ok(a):
            self._yayinci_listesi_yaz(a.yayincilar)
        D.arka(D.ayarlari_oku, ok=ok)

    # ------------------------------------------------------------ 2) tespit
    def _tespit_kur(self):
        gl = self.sayfa["tespit"]
        ust = QHBoxLayout()
        ust.addWidget(etiket("Bir yayında chat hızı normalinin kaç katına çıkarsa 'an' sayılsın?", "govde", T.YAZI2, kelime=True), 1)
        self.seg = Segment(["Basit", "Gelişmiş"], 0)
        self.seg.secildi.connect(lambda i: self._tespit_mod(i == 1))
        ust.addWidget(self.seg)
        gl.addLayout(ust)
        self.tespit_kart = AyarBolumu("Tespit eşikleri", "Değişiklikler bir sonraki olaydan itibaren geçerli olur (dinleyiciyi yeniden başlatmak gerekmez).")
        self.gelismis_not = _Not("Ne yaptığını biliyorsan değiştir.")
        self.gelismis_not.hide()
        self.tespit_kart.layout_().addWidget(self.gelismis_not)
        self._esik_satirlari = {}
        try:
            bilgiler = D.esik_bilgileri("tespit")
        except Exception:       # noqa
            bilgiler = []
        self._esik_hata = {}
        for b in sorted(bilgiler, key=lambda x: (x.anahtar not in BASIT, BASIT.index(x.anahtar) if x.anahtar in BASIT else 0)):
            kontrol = EsikKontrol(b, b.varsayilan)
            satir = AyarSatiri(b.ad, b.aciklama, kontrol)
            hata = _HataEtiketi()
            sar = QWidget()
            sl = QVBoxLayout(sar)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(0)
            sl.addWidget(satir)
            sl.addWidget(hata)
            self.tespit_kart.ekle(sar)
            kontrol.degisti.connect(self._kontrol)
            self._alan("tespit." + b.anahtar, kontrol.deger, kontrol.ata, satir)
            self._esik_satirlari[b.anahtar] = (sar, hata, kontrol)
            sar.setVisible(b.anahtar in BASIT)
        self._onizleme_yazi = QLabel("")
        self._onizleme_yazi.setStyleSheet(f"{T.tip_qss('govde')} color:{T.SARI}; padding:12px 0;")
        self._onizleme_yazi.setWordWrap(True)
        self._onizleme_yazi.hide()
        self.tespit_kart.layout_().addWidget(self._onizleme_yazi)
        gl.addWidget(self.tespit_kart)

    def _tespit_mod(self, gelismis):
        for k, (sar, h, kon) in self._esik_satirlari.items():
            sar.setVisible(gelismis or k in BASIT)
        self.gelismis_not.setVisible(gelismis)

    def _tespit_degerleri(self):
        return {k[7:]: self._deger(k) for k in self.alanlar if k.startswith("tespit.")}

    def _tespit_dogrula(self):
        try:
            temiz, hatalar = D.esikleri_dogrula("tespit", self._tespit_degerleri())
        except Exception:       # noqa
            return
        for k, (sar, h, kon) in self._esik_satirlari.items():
            h.goster(hatalar.get(k, ""))
        self.b_kaydet.setEnabled(not hatalar)

    def _onizleme_hesapla(self):
        if not any(k.startswith("tespit.") for k in self.degisenler()):
            return
        yeni = self._tespit_degerleri()
        eski = {k[7:]: v for k, v in self.kayitli.items() if k.startswith("tespit.")}

        def is_():
            return D.tespit_onizleme(yeni), D.tespit_onizleme(eski)

        def ok(r):
            a, b = r
            self._onizleme_yazi.setText(f"Bu eşikle son saatlerde {B.sayi(a.get('toplam', 0))} an bulunurdu "
                                        f"(şu an {B.sayi(b.get('toplam', 0))}).")
            self._onizleme_yazi.show()
        D.arka(is_, ok=ok, hata=lambda e: self._onizleme_yazi.hide())

    # ------------------------------------------------------------ 3) görseller
    def _gorsel_kur(self):
        gl = self.sayfa["gorseller"]
        k = AyarBolumu("Yorum görselleri", "Videoya düşecek yorum görsellerinde nick nasıl görünsün?")
        satir = QWidget()
        h = QHBoxLayout(satir)
        h.setContentsMargins(0, 12, 0, 12)
        h.setSpacing(24)
        sol = QVBoxLayout()
        sol.setSpacing(4)
        self.r_maske = QRadioButton("Maskeli (k***23)")
        self.r_gercek = QRadioButton("Gerçek nick")
        for r in (self.r_maske, self.r_gercek):
            r.setStyleSheet(f"QRadioButton {{ padding:10px 8px; spacing:10px; color:{T.YAZI}; font-weight:600; }}"
                            f"QRadioButton::indicator {{ width:12px; height:12px; border-radius:8px; border:2px solid {T.CIZGI_GUCLU}; }}"
                            f"QRadioButton::indicator:checked {{ width:6px; height:6px; border-radius:8px; border:5px solid {T.MARKA_DUGME}; background:#fff; }}"
                            f"QRadioButton:focus {{ border:2px solid {T.SARI}; border-radius:8px; }}")
            sol.addWidget(r)
        self.r_maske.setChecked(True)
        self.onizleme = _NickOnizleme()
        self.onizleme.setFixedWidth(300)
        h.addLayout(sol)
        h.addWidget(self.onizleme)
        h.addStretch()
        k.ekle(satir)
        k.ekle(etiket("PDF'lerde nick her zaman gerçektir; bu ayar sadece yorum görsellerini ve taslağı etkiler.", "kucuk", T.YAZI2,
                      kelime=True))
        self.r_maske.toggled.connect(lambda c: (self.onizleme.ata(c), self._kontrol()))
        self._gorsel_satir = None
        self._alan("gorsel_nick", lambda: "maskeli" if self.r_maske.isChecked() else "gercek",
                   lambda v: (self.r_maske.setChecked(v != "gercek"), self.r_gercek.setChecked(v == "gercek")), None)
        gl.addWidget(k)

    # ------------------------------------------------------------ 4) bildirimler
    def _bildirim_kur(self):
        gl = self.sayfa["bildirimler"]
        k = AyarBolumu("Bildirimler")
        for anahtar, ad, ac in BILDIRIM_ADLARI:
            an = Anahtar()
            an.toggled.connect(self._kontrol)
            if anahtar == "ses":
                w = QWidget()
                wh = QHBoxLayout(w)
                wh.setContentsMargins(0, 0, 0, 0)
                wh.setSpacing(12)
                dene = Dugme("Sesi dene", "ikincil", "volume-2", 36)
                dene.clicked.connect(self._ses_dene)
                wh.addWidget(dugme_kilitle(dene))
                wh.addWidget(an)
                kontrol = w
            else:
                kontrol = an
            satir = k.satir(ad, ac, kontrol)
            self._alan("bildirim." + anahtar, an.isChecked, an.setChecked, satir)
        gl.addWidget(k)

    def _ses_dene(self):
        for komut in (["canberra-gtk-play", "-i", "message"], ["paplay", "/usr/share/sounds/freedesktop/stereo/message.oga"]):
            if shutil.which(komut[0]):
                try:
                    subprocess.Popen(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                except OSError:
                    pass
        QApplication.beep()

    # ------------------------------------------------------------ 5) indirme klasörleri
    def _indirme_kur(self):
        gl = self.sayfa["indirme"]
        self._klasorler: list[str] = []
        self.indirme_kart = AyarBolumu("İndirme klasörleri", "Olaydan sonraki 30 dakikada bu klasörlere inen .mp4 dosyaları sorulur.")
        self.indirme_liste = QVBoxLayout()
        self.indirme_liste.setSpacing(0)
        self.indirme_kart.layout_().addLayout(self.indirme_liste)
        ek = Dugme("Klasör ekle…", "ikincil", "plus", 40)
        ek.clicked.connect(self._klasor_ekle)
        self.indirme_kart.layout_().addSpacing(8)
        self.indirme_kart.layout_().addWidget(dugme_kilitle(ek), 0, Qt.AlignmentFlag.AlignLeft)
        self.indirme_kart.layout_().addSpacing(8)
        gl.addWidget(self.indirme_kart)
        self._alan("indirme", lambda: list(self._klasorler), self._klasor_ata, None)

    def _klasor_ata(self, l):
        self._klasorler = list(l)

    def _indirme_yaz(self):
        temizle(self.indirme_liste)
        if not self._klasorler:
            self.indirme_liste.addWidget(etiket("Klasör yok. Aşağıdan ekle.", "govde", T.YAZI2))
        for yol in self._klasorler:
            f = QFrame()
            f.setFixedHeight(52)
            f.setObjectName("KlasorRow")
            f.setStyleSheet(f"QFrame#KlasorRow {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
            h = QHBoxLayout(f)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(12)
            var = Path(yol).expanduser().is_dir()
            ik = QLabel()
            ik.setPixmap(piksel("folder-open", 18, T.YAZI2 if var else T.YAZI3))
            ik.setStyleSheet("border:none;")
            h.addWidget(ik)
            kisa = str(yol).replace(str(Path.home()), "~")
            e = KisaEtiket(kisa, orta=True)
            e.setFont(T.tip("mono"))
            e.setStyleSheet(f"color:{T.YAZI if var else T.YAZI3}; border:none;")
            h.addWidget(e, 1)
            if not var:
                h.addWidget(Cip("Bulunamadı", "gri"))
            d = Dugme("Kaldır", "hayalet", "x", 36)
            d.clicked.connect(lambda _=False, y=yol: self._klasor_kaldir(y))
            h.addWidget(dugme_kilitle(d))
            self.indirme_liste.addWidget(f)

    def _klasor_ekle(self):
        bas = str(Path.home())
        yol = QFileDialog.getExistingDirectory(self, "İzlenecek klasörü seç", bas)
        if yol and yol not in self._klasorler:
            self._klasorler.append(yol)
            self._indirme_yaz()
            self._kontrol()

    def _klasor_kaldir(self, yol):
        self._klasorler = [k for k in self._klasorler if k != yol]
        self._indirme_yaz()
        self._kontrol()

    # ------------------------------------------------------------ 6) başlangıç
    def _baslangic_kur(self):
        gl = self.sayfa["baslangic"]
        k = AyarBolumu("Başlangıç")
        for anahtar, ad, ac in BASLANGIC_ADLARI:
            an = Anahtar()
            an.toggled.connect(self._kontrol)
            if anahtar == "oturumda_baslat" and not D.otomatik_baslat_destekli():
                an.setEnabled(False)
                an.setToolTip("Bu özellik şimdilik sadece Linux'ta var.")
            satir = k.satir(ad, ac, an)
            self._alan("baslangic." + anahtar, an.isChecked, an.setChecked, satir)
        gl.addWidget(k)

    # ------------------------------------------------------------ 7) ağ
    def _ag_kur(self):
        gl = self.sayfa["ag"]
        k = AyarBolumu("Ağ", "Kick'e doğrudan bağlanılamıyorsa telefon proxy'si üzerinden bağlanılır.")
        self.an_proxy = Anahtar()
        self.an_proxy.toggled.connect(self._kontrol)
        s1 = k.satir("Proxy kullan", "Kapalıysa Kick'e doğrudan bağlanılır.", self.an_proxy)
        self.an_otomatik = Anahtar()
        self.an_otomatik.toggled.connect(self._kontrol)
        s0 = k.satir("Telefonun adresini otomatik bul (önerilen)",
                     "Telefonun bağlantı adresi değişse bile uygulama yeni adresi kendisi bulur.", self.an_otomatik)
        self.port_giris = QSpinBox()
        self.port_giris.setRange(1, 65535)
        self.port_giris.setValue(1080)
        self.port_giris.setFixedWidth(110)
        self.port_giris.lineEdit().setTextMargins(12, 0, 0, 0)
        self.port_giris.valueChanged.connect(self._kontrol)
        sp = k.satir("Proxy portu", "Telefondaki proxy uygulamasının port numarası. Çoğu zaman 1080.", self.port_giris)
        self.proxy_giris = QLineEdit()
        self.proxy_giris.setPlaceholderText("http://adres:port")
        self.proxy_giris.setMinimumWidth(200); self.proxy_giris.setMaximumWidth(300)
        self.proxy_giris.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.proxy_giris.textChanged.connect(self._kontrol)
        self.s_elle = k.satir("Proxy adresi (elle)", "Otomatik bulunamazsa kullanılır. Örnek: http://proxy.example:1080", self.proxy_giris)
        s2 = self.s_elle
        self.proxy_hata = _HataEtiketi()
        k.layout_().addWidget(self.proxy_hata)
        self._alan("proxy_kullan", self.an_proxy.isChecked, self.an_proxy.setChecked, s1)
        self._alan("proxy", lambda: self.proxy_giris.text().strip(), self.proxy_giris.setText, s2)
        self._alan("proxy_otomatik", self.an_otomatik.isChecked, self.an_otomatik.setChecked, s0)
        self._alan("proxy_port", self.port_giris.value, self.port_giris.setValue, sp)
        kont = QWidget()
        hk = QHBoxLayout(kont)
        hk.setContentsMargins(0, 8, 0, 0)
        hk.setSpacing(12)
        self.b_gecit = Dugme("Şimdi kontrol et", "ikincil", "refresh-cw", 40)
        self.b_gecit.clicked.connect(self._gecit_kontrol)
        hk.addWidget(dugme_kilitle(self.b_gecit))
        self.gecit_sonuc = QLabel("")
        self.gecit_sonuc.setWordWrap(True)
        self.gecit_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")
        hk.addWidget(self.gecit_sonuc, 1)
        k.ekle(kont)
        self.kullanilan = etiket("", "kucuk", T.YAZI3, kelime=True)
        k.ekle(self.kullanilan)
        self._gecit_ilk = False
        satir = QWidget()
        h = QHBoxLayout(satir)
        h.setContentsMargins(0, 12, 0, 12)
        h.setSpacing(12)
        self.b_ag = Dugme("Bağlantıyı dene", "ikincil", "wifi", 40)
        self.b_ag.clicked.connect(self._ag_dene)
        h.addWidget(dugme_kilitle(self.b_ag))
        self.ag_sonuc = QLabel("")
        self.ag_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")
        self.ag_sonuc.setWordWrap(True)
        h.addWidget(self.ag_sonuc, 1)
        k.ekle(satir)
        k.ekle(etiket("Deneme, kayıtlı ayarlarla yapılır. Değiştirdiysen önce Kaydet.", "kucuk", T.YAZI3, kelime=True))
        gl.addWidget(k)

    def _ag_ilk(self):
        if not self._gecit_ilk:
            self._gecit_ilk = True
            self._gecit_kontrol()

    def _gecit_kontrol(self):
        self.b_gecit.yukleniyor(True)
        self.gecit_sonuc.setText("Telefon aranıyor…")
        self.gecit_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")

        def bitti(metin, renk):
            self.b_gecit.yukleniyor(False)
            self.gecit_sonuc.setTextFormat(Qt.TextFormat.RichText)
            self.gecit_sonuc.setText(f'<span style="color:{renk}">●</span>&nbsp; {metin}')
            self.gecit_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI};")

        def ok(r):
            if r is None or not getattr(r, "proxy", None) or getattr(r, "kaynak", None) is None:
                bitti("Ağ geçidi bulunamadı — elle girilen adres kullanılacak.", T.HATA_CERCEVE)
            elif r.ulasilabilir:
                bitti(f"Bulundu: {r.proxy} · erişilebilir", T.CANLI)
            else:
                bitti("Bulundu ama proxy yanıt vermiyor — telefonda proxy uygulaması açık mı?", T.UYARI)
        D.arka(D.ag_gecidi_algila, ok=ok, hata=lambda e: bitti("Kontrol yapılamadı — " + D.hata_metni(e), T.HATA_CERCEVE))

    def _kullanilan_yaz(self):
        d = getattr(self.depo, "durum", None) if self.depo is not None else None
        p = getattr(d, "proxy_adresi", None) if d is not None and getattr(d, "calisiyor", False) else None
        self.kullanilan.setText(f"Dinleyicinin şu an kullandığı proxy: {p}" if p else "")
        self.kullanilan.setVisible(bool(p))

    def _proxy_dogrula(self):
        oto = self.an_otomatik.isChecked()
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        if self.proxy_giris.graphicsEffect() is None:
            self.proxy_giris.setGraphicsEffect(QGraphicsOpacityEffect(self.proxy_giris))
        self.proxy_giris.graphicsEffect().setOpacity(0.55 if oto else 1.0)
        self.s_elle.setToolTip("Otomatik bulma açık; bu adres yalnız telefon bulunamazsa kullanılır." if oto else "")
        self._kullanilan_yaz()
        p = self.proxy_giris.text().strip()
        hata = ""
        if self.an_proxy.isChecked() and (p or not oto) and not PROXY_RE.match(p):
            hata = "Adres 'http://adres:port' biçiminde olmalı."
        self.proxy_hata.goster(hata)
        self.b_kaydet.setEnabled(not hata and not any(h.isVisible() for _, h, _ in self._esik_satirlari.values()))

    def _ag_dene(self):
        self.b_ag.yukleniyor(True)
        self.ag_sonuc.setText("Kick'e bağlanılıyor…")

        def ok(r):
            self.b_ag.yukleniyor(False)
            if r.tamam:
                self.ag_sonuc.setText(f"Kick'e ulaşılıyor ✓ ({r.ms} ms · {'proxy' if r.ag_durumu == 'proxy' else 'doğrudan'})")
                self.ag_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.CANLI};")
            else:
                self.ag_sonuc.setText("Ulaşılamıyor ✕ — proxy açık mı? Telefonda proxy uygulamasını kontrol et.")
                self.ag_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_YAZI};")

        def hata(e):
            self.b_ag.yukleniyor(False)
            self.ag_sonuc.setText("Ulaşılamıyor ✕ — " + D.hata_metni(e))
            self.ag_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_YAZI};")
        D.arka(D.ag_testi, ok=ok, hata=hata)

    # ------------------------------------------------------------ 8) webhook / tünel
    def _tunel_kur(self):
        gl = self.sayfa["tunel"]
        self.tunel_uyari = QVBoxLayout()
        gl.addLayout(self.tunel_uyari)
        k = AyarBolumu("Webhook / Tünel", "Kick'in mesajları bize ulaştırdığı adres. Adres değişirse Kick'e yeniden girmen gerekir.")
        self.t_adres = KopyalaAlani("")
        k.satir("Adres", "", self.t_adres, altta=True)
        self.t_durum = QLabel("")
        self.t_saglik = QLabel("")
        self.t_kick = QLabel("")
        self.t_mesaj = QLabel("")
        for ad, l in (("Tünel durumu", self.t_durum), ("Son sağlık testi", self.t_saglik), ("Kick tarafı", self.t_kick),
                      ("Son mesaj", self.t_mesaj)):
            l.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI};")
            k.satir(ad, "", l)
        satir = QWidget()
        h = AkisDuzeni(satir, 8, 8)             # dar alanda düğmeler alt satıra kayar
        h.setContentsMargins(0, 14, 0, 8)
        self.b_test = Dugme("Adresi test et", "ikincil", "refresh-cw", 40)
        self.b_test.clicked.connect(self._adres_test)
        self.b_yeniden = Dugme("Tüneli yeniden aç", "ikincil", "rotate-ccw", 40)
        self.b_yeniden.clicked.connect(self._tunel_yeniden)
        self.b_kick = Dugme("Kick ayarlarını aç", "ikincil", "external-link", 40)
        self.b_kick.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://kick.com/settings/developer")))
        self.b_guncelledim = Dugme("Güncelledim", "birincil", "check", 40)
        self.b_guncelledim.clicked.connect(lambda: D.arka(D.adres_onayla, ok=lambda _: self._tunel_yokla(),
                                                          hata=lambda e: self._toast("hata", "Onaylanamadı", D.hata_metni(e))))
        self.b_guncelledim.hide()
        for b in (self.b_test, self.b_yeniden, self.b_kick, self.b_guncelledim):
            h.addWidget(dugme_kilitle(b))
        k.ekle(satir)
        self.t_sonuc = QLabel("")
        self.t_sonuc.setWordWrap(True)
        self.t_sonuc.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")
        k.layout_().addWidget(self.t_sonuc)
        gl.addWidget(k)
        self._tunel_okuyor = False
        self._adres_degisti_goster = None

    def _tunel_yokla(self):
        if self._tunel_okuyor:
            return
        self._tunel_okuyor = True

        def is_():
            return D.durum(), D.adres_durumu()

        def ok(r):
            self._tunel_okuyor = False
            d, adres = r
            t = d.tunel
            self.t_adres.setMetin(adres.mevcut or (t.webhook_url if t else "") or "Adres henüz yok (tünel açılıyor)", adres.mevcut or None)
            ad = {"calisiyor": "Açık", "aciliyor": "Açılıyor", "yeniden_aciliyor": "Yeniden açılıyor", "hata": "Hata",
                  "kapali": "Kapalı", "yanit_vermiyor": "Yanıt vermiyor"}.get(t.durum if t else "kapali", "Kapalı")
            self.t_durum.setText(("● " if ad == "Açık" else "○ ") + ad)
            self.t_durum.setStyleSheet(f"{T.tip_qss('govde')} color:{T.CANLI if ad == 'Açık' else T.YAZI};")
            sh = t.son_saglik if t else None
            self.t_saglik.setText(f"{B.goreli(sh.zaman)} · {'başarılı' if sh.basarili else 'başarısız'}" if sh else "Henüz test edilmedi")
            self.t_kick.setText("Webhook açık ✓" if d.kick_webhook_acik else "Webhook kapalı ✕")
            sn = None
            for y in d.yayincilar:
                if y.son_mesaj_zamani:
                    sn = max(sn or 0, y.son_mesaj_zamani)
            self.t_mesaj.setText(f"{B.goreli(sn)} geldi" if sn else "Bu oturumda henüz mesaj gelmedi")
            self._tunel_uyari_yaz(adres)

        def hata(e):
            self._tunel_okuyor = False
            self.t_durum.setText("Okunamadı: " + D.hata_metni(e))
        D.arka(is_, ok=ok, hata=hata)

    def _tunel_uyari_yaz(self, adres):
        """Uyarı yalnız üstteki bantta; burada sadece 'Güncelledim' düğmesi görünür (adres değiştiyse)."""
        self.b_guncelledim.setVisible(bool(adres.degisti))

    def _adres_test(self):
        self.b_test.yukleniyor(True)

        def ok(r):
            self.b_test.yukleniyor(False)
            self.t_sonuc.setText(f"Adres dışarıdan açılıyor ✓ ({r.ms} ms)" if r.tamam else
                                 "Adres dışarıdan açılmıyor ✕ — tünel açık mı? 'Tüneli yeniden aç'ı dene.")

        def hata(e):
            self.b_test.yukleniyor(False)
            self.t_sonuc.setText(D.hata_metni(e))
        D.arka(D.adres_testi, ok=ok, hata=hata)

    def _tunel_yeniden(self):
        if not Onay.sor(self, "Tünel yeniden açılsın mı?", "Adres değişebilir; Kick'e yeniden girmen gerekebilir.", "Vazgeç", "Yeniden aç"):
            return
        self.b_yeniden.yukleniyor(True)

        def ok(_):
            self.b_yeniden.yukleniyor(False)
            self._toast("bilgi", "Tünel yeniden açılıyor", "Birkaç saniye sürebilir.")
            self._tunel_yokla()

        def hata(e):
            self.b_yeniden.yukleniyor(False)
            self._toast("hata", "Tünel açılamadı", D.hata_metni(e))
        D.arka(D.tunel_yeniden_ac, ok=ok, hata=hata)

    # ------------------------------------------------------------ kaydet
    def kaydet(self):
        d = self.degisenler()
        if not d or self._kaydediliyor or not self.b_kaydet.isEnabled():
            return
        kw = {}
        tes = {k[7:]: self._deger(k) for k in d if k.startswith("tespit.")}
        if tes:
            kw["tespit"] = tes
        if "gorsel_nick" in d:
            kw["gorsel_nick"] = self._deger("gorsel_nick")
        if any(k.startswith("bildirim.") for k in d):
            kw["bildirim"] = {k[9:]: self._deger(k) for k in self.alanlar if k.startswith("bildirim.")}
        bas_d = [k for k in d if k.startswith("baslangic.")]
        if bas_d:
            kw["baslangic"] = {k[10:]: self._deger(k) for k in self.alanlar if k.startswith("baslangic.")}
        if "indirme" in d:
            kw["indirme_klasorleri"] = self._deger("indirme")
        if "proxy_kullan" in d:
            kw["proxy_kullan"] = self._deger("proxy_kullan")
        if "proxy" in d:
            kw["proxy"] = self._deger("proxy")
        if "proxy_otomatik" in d:
            kw["proxy_otomatik"] = self._deger("proxy_otomatik")
        if "proxy_port" in d:
            kw["proxy_port"] = self._deger("proxy_port")
        kes_d = [k for k in d if k.startswith("kesit.")]
        if kes_d:
            kw_kesit = self._kesit_sozluk()
        onz_d = [k for k in d if k.startswith("onizleme.")]
        kw_onz = self._onizleme_kaydet_alanlari(onz_d) if onz_d else {}
        oto = self._deger("baslangic.oturumda_baslat") if "baslangic.oturumda_baslat" in d else None
        self._kaydediliyor = True
        self.b_kaydet.yukleniyor(True)

        def is_():
            if oto is not None:
                D.otomatik_baslat_ayarla(bool(oto))
            if kes_d:
                KD.kesit_ayarlari_kaydet(kw_kesit)
            if kw_onz:
                D.sv.onizleme_ayar_kaydet(**kw_onz)
            kw2 = dict(kw)
            if not kw2:
                return None
            if "baslangic" in kw2:
                kw2["baslangic"] = {k: v for k, v in kw2["baslangic"].items()}
            return D.ayarlari_kaydet(**kw2)

        def ok(sonuc):
            self._kaydediliyor = False
            self.b_kaydet.yukleniyor(False)
            for k in d:
                self.kayitli[k] = self._deger(k)
            self._kontrol()
            if kw_onz and self.pencere is not None and hasattr(self.pencere, "onizleme_cipi_yenile"):
                self.pencere.onizleme_cipi_yenile()
            if kw_onz:
                self._onz_yenile()
            if sonuc is not None and sonuc.yeniden_baslatma_gerekli:
                self._toast("basari", "Ayarlar kaydedildi.", "Dinleyicinin yeniden başlaması gerekiyor.",
                            [("Şimdi yeniden başlat", self._dinleyici_yeniden)])
            elif onz_d and not (kes_d or tes or kw):
                self._toast("basari", "Önizleme ayarları kaydedildi.")
            elif kes_d:
                self._toast("basari", "Ayarlar kaydedildi.", "Yeni kesit ayarları bir sonraki olaydan itibaren geçerli.")
            elif tes:
                self._toast("basari", "Ayarlar kaydedildi.", "Yeni eşikler bir sonraki olaydan itibaren geçerli.")
            else:
                self._toast("basari", "Ayarlar kaydedildi.")

        def hata(e):
            self._kaydediliyor = False
            self.b_kaydet.yukleniyor(False)
            h = getattr(e, "hatalar", None) or {}
            self._onizleme_hata_goster(h)
            for k, m in h.items():
                if k in self._esik_satirlari:
                    self._esik_satirlari[k][1].goster(m)
                elif k in ("proxy", "proxy_port"):
                    self.proxy_hata.goster(m)
                elif k == "yayincilar":
                    self._toast("hata", "Yayıncı listesi geçersiz", m)
            self._toast("hata", "Ayarlar kaydedilemedi", D.hata_metni(e))
        D.arka(is_, ok=ok, hata=hata)

    def _dinleyici_yeniden(self):
        if self.depo is not None and hasattr(self.depo, "tekrar_dene"):
            self.depo.tekrar_dene()
        else:
            D.arka(D.sv.yeniden_baslat, ok=lambda _: self._toast("basari", "Dinleyici yeniden başlatıldı"),
                   hata=lambda e: self._toast("hata", "Yeniden başlatılamadı", D.hata_metni(e)))
