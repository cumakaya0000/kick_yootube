"""Ana pencere iskeleti: sol menü (232 px) + üst çubuk (durum çipleri, zil) + sayfa yığını + uyarı bandı yuvası.
Sayfalar: ana, yayinci (F1); olaylar, olay_detay, ayarlar (F2, yoksa yer tutucu). gezin(hedef, **param) tek yönlendirme."""
import importlib
import os
import sys
import time
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget, QSizePolicy)

from .ortak import tema as T
from .ortak import bicim as B
from .ortak.bilesenler import (Avatar, Dugme, Elide, Rozet, Ayirac, etiket, ikon_etiketi, onay_sor)
from .ortak.ikon import ikon, piksel
from .ortak.calisanlar import arka_plan, hata_metni
from .ortak import sinirlar as SN

PROJE = Path(__file__).resolve().parent.parent
try:
    from olayani import sistem as _sistem
    SURUM = _sistem.surum() or "0.2.0"
except Exception:
    SURUM = "0.2.0"
MENU_DAR = 64                       # v3: 800-1023 px pencerede yalnız ikon
MENU_DAR_ESIK = 1024



def uygulama_simgesi():
    ic = QIcon.fromTheme("olay-ani")
    if ic.isNull():
        for yol in (PROJE / "paket/simge/olay-ani-256.png", PROJE / "paket/simge/olay-ani.svg"):
            if yol.exists(): return QIcon(str(yol))
        ic = QIcon()
    return ic

def _hafif_baslat(balon=False):
    """Hafif tepsi sürecini bağımsız başlatır (bu süreç çıkınca ölmesin). Testlerde değiştirilir."""
    from .tepsi_hafif import uygulamayi_baslat
    uygulamayi_baslat(["--tepside"] + (["--balon"] if balon else []))


def bellek_iade():
    """glibc: boşta kalan yığın belleğini işletim sistemine geri verir (Linux dışında yapılacak bir şey yok)."""
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception: pass


def tepsi_simgesi(renk):
    """Uygulama simgesi + sağ altta durum noktası."""
    taban = uygulama_simgesi().pixmap(64, 64)
    if taban.isNull(): taban = QPixmap(64, 64); taban.fill(QColor(T.MARKA))
    pm = QPixmap(taban); p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(renk)); p.setPen(QPen(QColor("#FFFFFF"), 3)); p.drawEllipse(40, 40, 22, 22); p.end(); return QIcon(pm)


def _f2(modul, *adlar):
    """F2 modülünden sınıf al; yoksa None."""
    try:
        m = importlib.import_module(f"arayuz.{modul}")
    except ImportError as e:
        if modul.split(".")[-1] in str(e): return None
        raise
    for a in adlar:
        if hasattr(m, a): return getattr(m, a)
    return None


class YerTutucu(QWidget):
    """F2 sayfası henüz yoksa gösterilir."""
    def __init__(self, ad):
        super().__init__(); v = QVBoxLayout(self); v.setAlignment(Qt.AlignCenter); self.ad = ad
        from .ortak.bilesenler2 import BosDurum
        v.addWidget(BosDurum("hourglass", "Bu ekran hazırlanıyor", f"{ad} ekranı henüz kurulmadı. Bir sonraki güncellemede burada olacak."))
    def baslik(self): return self.ad
    def yol(self): return []
    def ac(self, **p): pass
    def gorundu(self): pass
    def gizlendi(self): pass


# ---------------------------------------------------------------- sol menü parçaları
class MenuOgesi(QPushButton):
    def __init__(self, ad, ik, kisayol, parent=None):
        super().__init__(parent); self.setFixedHeight(40); self.setCheckable(True); self.ik = ik; self.ad = ad
        self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus); self.rozet = 0; self.dar = False
        self.setToolTip(f"{ad}  ({kisayol})"); self.setAccessibleName(ad)
        self.setStyleSheet(f"QPushButton{{border:none; border-radius:0; background:transparent; min-height:40px; padding:0;}}"
                           f"QPushButton:hover{{background:{T.HOVER};}} QPushButton:checked{{background:{T.SECILI_RGBA};}}"
                           f"QPushButton:focus{{border:2px solid {T.SARI};}}")
    def sayi_ata(self, n): self.rozet = n; self.update()
    def dar_ata(self, d): self.dar = bool(d); self.update()
    def paintEvent(self, e):
        super().paintEvent(e); p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if self.isChecked(): p.fillRect(0, 0, 3, self.height(), QColor(T.MARKA))
        renk = T.YAZI if self.isChecked() else T.YAZI2
        if self.dar:
            p.drawPixmap((self.width() - 20) // 2, 10, piksel(self.ik, 20, renk))
            if self.rozet: p.setPen(Qt.NoPen); p.setBrush(QColor(T.SARI)); p.drawEllipse(QRectF(self.width() - 18, 6, 10, 10))
            return
        p.drawPixmap(16, 10, piksel(self.ik, 20, renk)); p.setPen(QColor(renk)); p.setFont(T.font(14, 600 if self.isChecked() else 500))
        p.drawText(QRectF(48, 0, self.width() - 100, 40), Qt.AlignVCenter | Qt.AlignLeft, self.ad)
        if self.rozet:
            t = "99+" if self.rozet > 99 else str(self.rozet); f = T.font(11, 700); p.setFont(f); w = max(20, p.fontMetrics().horizontalAdvance(t) + 12)
            r = QRectF(self.width() - w - 14, 10, w, 20); p.setPen(Qt.NoPen); p.setBrush(QColor(T.SARI)); p.drawRoundedRect(r, 10, 10)
            p.setPen(QColor(T.YAZI_TERS)); p.drawText(r, Qt.AlignCenter, t)


class YayinciSatiri(QPushButton):
    def __init__(self, slug, parent=None):
        super().__init__(parent); self.slug = slug; self.setFixedHeight(40); self.setCursor(Qt.PointingHandCursor); self.setCheckable(True)
        self.setFocusPolicy(Qt.TabFocus); self.canli = False; self.deger = None; self.sessiz = False; self.dar = False
        self.setStyleSheet(f"QPushButton{{border:none; border-radius:0; background:transparent; min-height:40px;}}"
                           f"QPushButton:hover{{background:{T.HOVER};}} QPushButton:checked{{background:{T.SECILI_RGBA};}}"
                           f"QPushButton:focus{{border:2px solid {T.SARI};}}")
        self.setToolTip(B.gosterim_adi(slug)); self.av = Avatar(slug, 28, self); self.av.move(14, 6); self.av.setAttribute(Qt.WA_TransparentForMouseEvents)
    def ayarla(self, canli, deger, sessiz=False):
        self.canli, self.deger, self.sessiz = canli, deger, sessiz; self.update()
    def dar_ata(self, d):
        self.dar = bool(d); self.av.move((MENU_DAR - 28) // 2 if d else 14, 6); self.update()
    def paintEvent(self, e):
        super().paintEvent(e); p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if self.isChecked(): p.fillRect(0, 0, 3, self.height(), QColor(T.MARKA))
        if self.dar:
            c = QColor(T.UYARI if (self.canli and self.sessiz) else (T.CANLI if self.canli else T.KAPALI))
            p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(QRectF(self.width() - 18, 28, 8, 8)); return
        sag = ""
        if self.canli and self.deger: sag = B.sayi(self.deger)
        w = (p.fontMetrics().horizontalAdvance(sag) + 8) if sag else 0
        p.setFont(T.font(14, 600 if self.isChecked() else 500)); p.setPen(QColor(T.YAZI if (self.canli or self.isChecked()) else T.YAZI2))
        ad = p.fontMetrics().elidedText(B.gosterim_adi(self.slug), Qt.ElideRight, self.width() - 56 - 46 - w)
        p.drawText(QRectF(52, 0, self.width() - 52 - 46 - w, 40), Qt.AlignVCenter | Qt.AlignLeft, ad)
        # sağ: nokta + değer (tabular)
        x = self.width() - 14
        if sag:
            p.setFont(T.font(12, 600, mono=False)); p.setPen(QColor(T.YAZI2)); wv = p.fontMetrics().horizontalAdvance(sag)
            p.drawText(QRectF(x - wv, 0, wv, 40), Qt.AlignVCenter | Qt.AlignRight, sag); x -= wv + 8
        c = QColor(T.UYARI if (self.canli and self.sessiz) else (T.CANLI if self.canli else T.KAPALI))
        p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(QRectF(x - 8, 16, 8, 8))


# ---------------------------------------------------------------- üst çubuk çipleri
class DurumCipi(QPushButton):
    """Nokta + etiket + değer; tıklayınca `ac(cip)` (panel). ton: canli|kapali|bilgi|uyari|hata|normal."""
    def __init__(self, ad, parent=None):
        super().__init__(parent); self.kisim = ad; self.setFixedHeight(32); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus)
        self._m = ""; self._k = ""; self._mod = 0; self._ton = "kapali"; self._ik = None; self._kisa = False
        self.setStyleSheet(f"QPushButton{{border:1px solid {T.CIZGI}; border-radius:16px; background:transparent; min-height:32px; padding:0;}}"
                           f"QPushButton:hover{{background:{T.HOVER}; border-color:{T.CIZGI_GUCLU};}} QPushButton:focus{{border:2px solid {T.SARI};}}")
    def cerceve_uyari(self, acik):
        """Sınır dolu gibi durumlarda çerçeve turuncu (tasarım §17.4)."""
        if getattr(self, "_cu", None) == acik: return
        self._cu = acik; self.setProperty("cerceveUyari", bool(acik))
        self.setStyleSheet(self.styleSheet().split("/*cu*/")[0] + (f"/*cu*/QPushButton{{border:1px solid {T.UYARI};}}" if acik else ""))
    def ayarla(self, metin, ton, ipucu="", ik=None, _kisa=False, kisa=None):
        """metin = tam metin (mod 0); kisa = dar modda gösterilen kısa metin (mod 1; yoksa ' · ' öncesi); mod 2 = yalnız nokta/ikon.
        Tam metin her zaman ipucundadır."""
        k = (metin, ton, ipucu, ik, kisa)
        if k == getattr(self, "_anahtar", None): return      # aynı istek: yeniden boyutlama/çizim yok
        self._anahtar = k
        self._m, self._ton, self._ik = metin, ton, ik
        self._k = kisa if kisa else (metin.split(" · ")[0] if " · " in metin else (metin.split(" ")[0] if metin.split(" ")[0] in ("Tünel", "Kick") else metin))
        self.setToolTip(f"{metin}\n{ipucu}" if ipucu and ipucu != metin else metin)
        self._uygula()
    def mod_ata(self, mod):
        if mod != self._mod: self._mod = mod; self._uygula()
    # Çip yuvaları: her çipin genişliği o an yazan metne değil, alabileceği EN UZUN olağan metne göredir -> durum değişince hiçbir çip
    # genişlemez, komşusu oynamaz. Daha uzunu "…" ile kısalır (tam metin ipucunda). (tam metinler, kısa metinler, çok dar pencere metinleri)
    _YUVA_METIN = {
        "dinleyici": (("Yanıt vermiyor", "Dinliyor · 23 sa 59 dk"), ("Yanıt vermiyor",), ("Dinleyici yanıtsız", "Dinleyici açılıyor…")),
        "tunel": (("Bağlantı · Geçici adres (değişken)", "Bağlantı · günlük sınır doldu"), ("Bağlantı",), ("Bağlantı · adres değişti",)),
        "kick": (("Kick · Mesaj geliyor", "Kick · 999 dk sessiz", "Kick dinlenmiyor"), ("Kick",), ("Kick",)),
        "kesit": (("Kesit · Duraklatıldı: engel", "Kesit · Engel · 30 dk"), ("Kesit %100", "Kesit 30 dk"), ("Kesit · Duraklatıldı",)),
        "onizleme": (("Bugün önizleme 9.999 MB · tarama 9.999 MB",), ("9.999 / 9.999 MB",), ("9.999 / 9.999 MB",)),
        "mesaj": (("Bugün 999,9 B mesaj",), ("999,9 B",), ("999,9 B",)),
        "kayip": (("Kayıp mesaj %99,9",), ("%99,9",), ("%99,9",)),
        "istatistik": (("Bugün 999,9 B mesaj",), ("999,9 B",), ("999,9 B",))}
    _cok_dar = False
    def genislik_mod(self, mod):
        if mod == 2: return 34
        y = getattr(self, "_yuva", None)
        if y is None: y = self._yuva = {}
        a = 2 if self._cok_dar and mod == 0 else mod
        if a not in y:
            fm = QApplicationFM(T.font(13, 600))
            y[a] = int(max(fm.horizontalAdvance(m) for m in self._YUVA_METIN[self.kisim][a]) + 2 + 18 + 22 + 16)
        return y[a]
    def _uygula(self):
        self.setFixedWidth(self.genislik_mod(self._mod)); self.update()
    def goruntulenen(self):
        return "" if self._mod == 2 else (self._m if self._mod == 0 else self._k)
    def paintEvent(self, e):
        super().paintEvent(e); p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        renk = {"canli": T.CANLI, "kapali": T.KAPALI, "bilgi": T.BILGI, "uyari": T.UYARI, "hata": T.HATA_CERCEVE, "normal": T.YAZI2}[self._ton]
        x = 12 if self._mod != 2 else (self.width() - (16 if self._ik else 8)) // 2
        if self._ik: p.drawPixmap(x, 8, piksel(self._ik, 16, renk)); x += 22
        else:
            p.setPen(Qt.NoPen); p.setBrush(QColor(renk)); p.drawEllipse(QRectF(x, 12, 8, 8)); x += 16
        if self._mod != 2:
            p.setFont(T.font(13, 600)); p.setPen(QColor(T.YAZI)); g = self.width() - x - 8; p.drawText(QRectF(x, 0, g, 32), Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(self.goruntulenen(), Qt.ElideRight, int(g)))

def QApplicationFM(font):
    from PySide6.QtGui import QFontMetrics
    return QFontMetrics(font)


class Panel(QFrame):
    """Çipin altında açılan küçük panel (Popup)."""
    def __init__(self, parent):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint); self.setObjectName("PanelPopup")
        self.setStyleSheet(f"QFrame#PanelPopup{{background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_KART}px;}}")
        self.v = QVBoxLayout(self); self.v.setContentsMargins(16, 16, 16, 16); self.v.setSpacing(10); self.setFixedWidth(360)
    def temizle(self):
        while self.v.count():
            it = self.v.takeAt(0)
            w_ = it.widget()
            if w_: w_.setParent(None); w_.deleteLater()
            elif it.layout():
                while it.layout().count():
                    w = it.layout().takeAt(0).widget()
                    if w: w.setParent(None); w.deleteLater()
    def goster(self, cip):
        self.adjustSize(); g = cip.mapToGlobal(QPoint(cip.width(), cip.height() + 6)); self.move(g.x() - self.width(), g.y()); self.show()


# ---------------------------------------------------------------- ana pencere
class AnaPencere(QWidget):
    sayfa_degisti = Signal(str)

    def __init__(self, depo, tepside=False):
        super().__init__()
        self.depo = depo; self.setObjectName("Zemin"); self.setWindowTitle("Olay Anı"); self.setMinimumSize(800, 600); self.resize(1440, 900)
        self.setWindowIcon(uygulama_simgesi()); self.sayfalar = {}; self._gizli_t = {}; self.gecmis = []; self.mevcut = None; self.mevcut_param = {}
        self._cikiyor = False; self.merkez = None; self._tepsi_bildirildi = False
        kok = QVBoxLayout(self); kok.setContentsMargins(0, 0, 0, 0); kok.setSpacing(0)
        from .ortak.ust_katman import UstKatman
        self.ust_katman = UstKatman(self)       # bantlar/uyarılar yerleşime GİRMEZ: üstte yüzer (arayüz zıplamaz)
        govde = QHBoxLayout(); govde.setContentsMargins(0, 0, 0, 0); govde.setSpacing(0); kok.addLayout(govde, 1)
        govde.addWidget(self._menu_kur()); sag = QVBoxLayout(); sag.setContentsMargins(0, 0, 0, 0); sag.setSpacing(0)
        sag.addWidget(self._ust_kur()); self.yigin = QStackedWidget(); sag.addWidget(self.yigin, 1); govde.addLayout(sag, 1)
        self.setFocusPolicy(Qt.StrongFocus)
        from . import kesit_depo
        self.kesit = kesit_depo.al(depo)
        self.kesit.motor_degisti.connect(self._cipleri_yaz); self.kesit.kuyruk_degisti.connect(self._cipleri_yaz)
        self._f2_kur(); self._onizleme_kur(); self._bekci_kur(); self._sayfalari_kur(); self._baglan(); self._kisayollar(); self._tepsi_kur()
        self._menu_uygula(); self.gezin("ana"); depo.baslat_yoklama(); self.setFocus(); QTimer.singleShot(6000, self._edit_kuyrugu_baslat)
        QTimer.singleShot(900, self._ilk_acilis)

    # ------------------------------------------------------------ iskelet
    def _menu_kur(self):
        m = QFrame(); m.setObjectName("Yan"); m.setFixedWidth(T.MENU_GENISLIK); self.menu = m
        m.setStyleSheet(f"QFrame#Yan{{background:{T.YAN}; border-right:1px solid {T.CIZGI};}}")
        v = QVBoxLayout(m); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        ust = QWidget(); ust.setFixedHeight(64); h = QHBoxLayout(ust); h.setContentsMargins(16, 0, 16, 0); h.setSpacing(12)
        lg = QLabel(); lg.setFixedSize(28, 28); lg.setPixmap(uygulama_simgesi().pixmap(28, 28)); h.addWidget(lg)
        self.menu_ad = etiket("Olay Anı", "baslik2"); h.addWidget(self.menu_ad); h.addStretch(1); v.addWidget(ust); self.menu_ust = h
        self.nav = {}
        for kod, ad, ik, ks in (("ana", "Ana Ekran", "layout-dashboard", "Ctrl+1"), ("olaylar", "Olaylar", "list-checks", "Ctrl+2"), ("oto_edit", "Oto Edit", "wand-2", "Ctrl+3"),
                                  ("youtube", "YouTube", "youtube", "Ctrl+4"), ("gecmis", "Geçmiş yayınlar", "history", "Ctrl+5"), ("ayarlar", "Ayarlar", "settings", "Ctrl+6")):
            b = MenuOgesi(ad, ik, ks); b.clicked.connect(lambda _=False, k=kod: self.gezin(k)); v.addWidget(b); self.nav[kod] = b
        v.addSpacing(16); e = etiket("YAYINCILAR", "mikro", T.YAZI3); e.setContentsMargins(16, 0, 0, 4); v.addWidget(e); self.yay_baslik = e
        self.yay_alan = QScrollArea(); self.yay_alan.setWidgetResizable(True); self.yay_alan.setFrameShape(QFrame.NoFrame); self.yay_alan.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.yay_icerik = QWidget(); self.yay_icerik.setStyleSheet("background:transparent;"); self.yay_v = QVBoxLayout(self.yay_icerik)
        self.yay_v.setContentsMargins(0, 0, 0, 0); self.yay_v.setSpacing(0); self.yay_v.addStretch(1); self.yay_alan.setWidget(self.yay_icerik)
        v.addWidget(self.yay_alan, 1); self.yay_satir = {}
        alt = QFrame(); alt.setFixedHeight(41); alt.setObjectName("MenuAlt"); self.menu_alt = alt
        alt.setStyleSheet(f"QFrame#MenuAlt{{border-top:1px solid {T.CIZGI}; background:transparent;}}")
        ah = QVBoxLayout(alt); ah.setContentsMargins(0, 0, 0, 0); ah.setSpacing(0)
        dur = QPushButton(); dur.setCursor(Qt.PointingHandCursor); dur.setFocusPolicy(Qt.TabFocus); dur.setAccessibleName("Dinleyici durumu"); self.alt_dugme = dur; dur.setFixedHeight(40)
        dur.setStyleSheet(f"QPushButton{{border:none; border-radius:0; background:transparent; text-align:left; padding:0; min-height:0;}} QPushButton:hover{{background:{T.HOVER};}}"
                          f"QPushButton:focus{{border:2px solid {T.SARI};}}")
        dh = QHBoxLayout(dur); dh.setContentsMargins(16, 0, 8, 0); dh.setSpacing(12)
        self.alt_nokta = QLabel(); self.alt_nokta.setFixedSize(10, 10); dh.addWidget(self.alt_nokta)
        ak = QVBoxLayout(); ak.setSpacing(0); ak.setAlignment(Qt.AlignVCenter); ak.setContentsMargins(0, 0, 0, 0)
        self.alt_a = etiket("Dinleyici kapalı", "govde_k"); self.alt_b = etiket("", "kucuk", T.YAZI3); self.alt_b.hide(); ak.addWidget(self.alt_a); ak.addWidget(self.alt_b)
        for w in (self.alt_a, self.alt_b): w.setAttribute(Qt.WA_TransparentForMouseEvents)
        dh.addLayout(ak, 1); dur.clicked.connect(lambda: self._panel_ac("dinleyici")); ah.addWidget(dur)
        v.addWidget(alt)
        return m

    def _ust_kur(self):
        u = QFrame(); u.setObjectName("Yan"); u.setFixedHeight(T.UST_YUKSEKLIK)
        u.setStyleSheet(f"QFrame#Yan{{background:{T.YAN}; border-bottom:1px solid {T.CIZGI};}}")
        h = QHBoxLayout(u); h.setContentsMargins(24, 0, 24, 0); h.setSpacing(8)
        self.geri = Dugme("", "hayalet", "chevron-left", 36, "Geri (Alt+←)"); self.geri.clicked.connect(self.geri_git); self.geri.hide(); h.addWidget(self.geri)
        self.baslik = QLabel(""); self.baslik.setStyleSheet(f"{T.tip_qss('baslik1')}"); h.addWidget(self.baslik)
        self.yol_et = QLabel(""); self.yol_et.setStyleSheet(f"color:{T.YAZI2}; {T.tip_qss('baslik2')}"); self.yol_et.hide(); self.yol_et.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.yol_et.setMinimumWidth(0); self._yol_tam = ""; h.addWidget(self.yol_et, 1000)
        h.addStretch(1)
        self.cipler = {k: DurumCipi(k) for k in ("dinleyici", "tunel", "kick", "kesit", "onizleme", "mesaj", "kayip", "istatistik")}
        for k, c in self.cipler.items():
            c.clicked.connect((lambda: self.gezin("ayarlar", bolum="onizleme")) if k == "onizleme" else (lambda _=False, k=k: self._panel_ac(k))); h.addWidget(c)
        self.daha = Dugme("", "ikincil", "ellipsis", 32, "Diğer durumlar"); self.daha.setFixedWidth(40); self.daha.hide(); self.daha.clicked.connect(self._daha_menusu); h.addWidget(self.daha)
        self.zil = Dugme("", "hayalet", "bell", 36, "Bildirimler (Ctrl+B)"); self.zil.clicked.connect(self.bildirimleri_ac); h.addWidget(self.zil)
        self.zil_sayi = QLabel("", self.zil); self.zil_sayi.setStyleSheet(f"background:{T.MARKA_DUGME}; color:#fff; border-radius:8px; font-size:10px; font-weight:700; padding:0 4px;")
        self.zil_sayi.setFixedHeight(16); self.zil_sayi.hide(); self.panel = Panel(self); return u

    def _f2_kur(self):
        """F2 bileşenleri: UyariBandi (bant.py), BildirimMerkezi (bildirim.py). Yoksa sessizce atlanır."""
        Bant = _f2("ekranlar.bant", "UyariBandi")
        if Bant:
            self.bant = Bant(self.depo, self); self.ust_katman.ekle(self.bant)
        Merkez = _f2("ekranlar.bildirim", "BildirimMerkezi")
        if Merkez:
            self.merkez = Merkez(self.depo, self)
            if hasattr(self.merkez, "okunmamis_degisti"): self.merkez.okunmamis_degisti.connect(self._zil_sayi)

    def _edit_kuyrugu_baslat(self):
        """Açılıştan birkaç sn sonra yarım kalan Oto Edit hazırlıkları sürsün (gerçek mod; iş parçacığında; modül yoksa sessiz)."""
        if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("OLAYANI_EDIT_TAKLIT"): return
        def is_():
            from olayani import edit_kuyrugu
            if hasattr(edit_kuyrugu, "baslat"): edit_kuyrugu.baslat()
        try:
            from . import depo_f2 as D
            D.arka(is_, hata=lambda e: None)
        except Exception: pass

    def _sayfalari_kur(self):
        from .ekranlar.ana_ekran import AnaEkran
        from .ekranlar.yayinci_detay import YayinciDetay
        from .ekranlar.gecmis import GecmisEkrani
        self.fabrika = {
            "ana": lambda: AnaEkran(self.depo, self), "yayinci": lambda: YayinciDetay(self.depo, self),
            "oto_edit": lambda: (_f2("ekranlar.oto_edit_ekrani", "OtoEditEkrani") or (lambda d, p: YerTutucu("Oto Edit")))(self.depo, self),
            "youtube": lambda: (_f2("ekranlar.youtube", "YouTubeEkrani") or (lambda d, p: YerTutucu("YouTube")))(self.depo, self),
            "gecmis": lambda: GecmisEkrani(self.depo, self),
            "olaylar": lambda: (_f2("ekranlar.olaylar", "OlaylarSayfasi") or (lambda d, p: YerTutucu("Olaylar")))(self.depo, self),
            "olay_detay": lambda: (_f2("ekranlar.olay_detay", "OlayDetaySayfasi") or (lambda d, p: YerTutucu("Olay Detay")))(self.depo, self),
            "ayarlar": lambda: (_f2("ekranlar.ayarlar", "AyarlarSayfasi") or (lambda d, p: YerTutucu("Ayarlar")))(self.depo, self)}

    def _baglan(self):
        d = self.depo
        d.durum_degisti.connect(self._durum); d.istatistik_degisti.connect(self._ist); d.yayincilar_degisti.connect(self._yayincilar_kur)
        d.olaylar_degisti.connect(self._olay_sayisi); d.islem_bitti.connect(self._islem_bitti); d.bildirimler_degisti.connect(lambda l: self._zil_sayi(self._zil_say_yedek()))
        d.baglanti_sorunu.connect(lambda m: self.toast("hata", "Veriler okunamadı", m))
        self._yayincilar_kur(d.yayincilar); self._durum(d.durum) if d.durum else self._cipleri_yaz()
        self._bag = None; self._bag_bekle = False; self._bag_t = QTimer(self); self._bag_t.timeout.connect(self._baglanti_oku); self._bag_t.start(5000); QTimer.singleShot(0, self._baglanti_oku)
        self._tepsi_t = QTimer(self); self._tepsi_t.timeout.connect(self._cipleri_yaz); self._tepsi_t.start(2000)
        self._bellek_t = QTimer(self); self._bellek_t.timeout.connect(self._bellek_bakimi); self._bellek_t.start(30000)

    # ------------------------------------------------------------ yönlendirme
    def sayfa(self, kod):
        if kod not in self.sayfalar:
            s = self.fabrika[kod](); self.sayfalar[kod] = s; self.yigin.addWidget(s)
        return self.sayfalar[kod]

    def gezin(self, hedef, _gecmis=True, **param):
        """hedef: 'ana' | 'youtube' | 'gecmis'(yayinci=) | 'olaylar'(yayinci=,etiket=) | 'olay_detay'(olay=Olay ya da tarih=,no=) | 'olay' (= olay_detay) | 'oto_edit'(olay=(tarih,no)|klasör, sekme='duzenle'|'hazir') | 'yayinci'(ad=, an_no=) | 'ayarlar'(bolum=)"""
        if hedef == "olay": hedef = "olay_detay"
        if hedef == "olay_detay" and "olay" not in param and "no" in param:
            o = self.depo.olay_bul(param.get("tarih") or self.depo.sv.bugun(), param["no"])
            if o is None: self.toast("uyari", "Olay bulunamadı", f"#{int(param['no']):03d} numaralı olay okunamadı."); return
            param = {**{k: v for k, v in param.items() if k not in ("tarih", "no")}, "olay": o}
        if hedef not in self.fabrika: return
        if _gecmis and self.mevcut == "ayarlar" and hedef != "ayarlar" and not self._ayar_onay(hedef, param): return
        if self.mevcut and _gecmis and (self.mevcut, ) != (hedef,) or (self.mevcut == hedef and _gecmis and param != self.mevcut_param):
            if self.mevcut: self.gecmis.append((self.mevcut, self.mevcut_param))
            self.gecmis = self.gecmis[-30:]
        s = self.sayfa(hedef); self._gizli_t.pop(hedef, None)
        if self.mevcut and self.mevcut in self.sayfalar and self.mevcut != hedef:
            try: self.sayfalar[self.mevcut].gizlendi()
            except Exception: pass
            self._gizli_t[self.mevcut] = time.monotonic()
        self.mevcut, self.mevcut_param = hedef, param
        try: s.ac(**param)
        except TypeError: s.ac()
        self.yigin.setCurrentWidget(s)
        try: s.gorundu()
        except Exception: pass
        self._ust_yaz(); self._menu_sec(); self.sayfa_degisti.emit(hedef)

    # ------------------------------------------------------------ bellek: uzun süre görünmeyen ağır sayfalar bırakılır
    AGIR_SAYFALAR = ("oto_edit", "youtube", "gecmis", "ayarlar", "olay_detay")
    BIRAKMA_SURESI = 180.0

    def _sayfa_birakilabilir(self, kod, s):
        """Kaydedilmemiş düzenleme / çalışan iş varsa False (riskli durumda bırakılmaz)."""
        try:
            if hasattr(s, "birakilabilir"): return bool(s.birakilabilir())
            if kod == "ayarlar": return not (hasattr(s, "kaydedilmemis") and s.kaydedilmemis())
            if kod == "oto_edit":
                from .ekranlar.oto_edit_bolumu import OtoEditBolumu
                return not any(b._uretiyor or b._ayar_degisti for b in s.findChildren(OtoEditBolumu))
            return True
        except Exception: return False

    def _sayfa_birak(self):
        if not shiboken6.isValid(self): return
        simdi = time.monotonic(); biraktim = False
        for kod, t in list(self._gizli_t.items()):
            s = self.sayfalar.get(kod)
            if s is None or kod == self.mevcut or kod not in self.AGIR_SAYFALAR or simdi - t < self.BIRAKMA_SURESI: continue
            if not self._sayfa_birakilabilir(kod, s): continue
            self._gizli_t.pop(kod, None); self.sayfalar.pop(kod, None)
            try: s.gizlendi()
            except Exception: pass
            self.yigin.removeWidget(s); s.hide(); s.deleteLater(); biraktim = True
        if biraktim: QTimer.singleShot(500, bellek_iade)

    def _ayar_onay(self, hedef=None, param=None):
        """Ayarlar'dan çıkarken kaydedilmemiş değişiklik varsa sor. True = devam."""
        a = self.sayfalar.get("ayarlar")
        try:
            if not (a and hasattr(a, "kaydedilmemis") and a.kaydedilmemis()): return True
        except Exception: return True
        from PySide6.QtWidgets import QDialog
        d = QDialog(self); d.setWindowFlag(Qt.FramelessWindowHint, True); d.setModal(True); d.setFixedWidth(460)
        d.setStyleSheet(f"QDialog{{background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_DIYALOG}px;}}")
        v = QVBoxLayout(d); v.setContentsMargins(24, 24, 24, 20); v.setSpacing(12)
        v.addWidget(etiket("Kaydedilmemiş değişiklikler var", "baslik2")); m = etiket("Ayarları kaydetmeden çıkarsan yaptığın değişiklikler gider.", "govde", T.YAZI2); m.setWordWrap(True); v.addWidget(m)
        h = QHBoxLayout(); h.addStretch(1); sonuc = {"k": "iptal"}
        for ad, kod, tur in (("İptal", "iptal", "ikincil"), ("Vazgeç", "vazgec", "tehlike"), ("Kaydet", "kaydet", "birincil")):
            b = Dugme(ad, tur); b.clicked.connect(lambda _=False, k=kod: (sonuc.update(k=k), d.accept())); h.addWidget(b)
        v.addSpacing(8); v.addLayout(h); d.exec(); k = sonuc["k"]
        if k == "kaydet":
            try: a.kaydet()
            except Exception: return False
            if hedef: self._kayit_bitince_git(a, hedef, dict(param or {}))
            return False        # kayıt arka planda: bitince (hatasızsa) hedefe geçilir, hata olursa Ayarlar'da kalınır
        if k == "vazgec":
            try: a.vazgec(sessiz=True)
            except Exception: pass
            return True
        return False

    def _kayit_bitince_git(self, a, hedef, param, deneme=0):
        """Ayar kaydı bitene kadar bekler; başarılıysa hedef sayfaya geçer (hata mesajını Ayarlar zaten gösterir)."""
        if not shiboken6.isValid(self): return
        if getattr(a, "_kaydediliyor", False) and deneme < 200:
            QTimer.singleShot(100, lambda: self._kayit_bitince_git(a, hedef, param, deneme + 1)); return
        if not a.kaydedilmemis() and self.mevcut == "ayarlar": self.gezin(hedef, **param)

    def geri_git(self):
        if self.gecmis:
            h, p = self.gecmis.pop(); self.gezin(h, _gecmis=False, **p)

    def olaya_git(self, tarih, no): self.gezin("olay_detay", tarih=tarih, no=no)
    def yayinciya_git(self, ad, an_no=None): self.gezin("yayinci", ad=ad, an_no=an_no)
    def olay_ac(self, olay): self.gezin("olay_detay", olay=olay)

    def _ust_yaz(self):
        s = self.sayfalar[self.mevcut]; yol = []
        try: yol = list(s.yol() or [])
        except Exception: pass
        b = s.baslik() if hasattr(s, "baslik") else ""
        if yol:
            self.baslik.setText(b); self._yol_tam = "› " + " › ".join(yol); self.yol_et.setToolTip(self._yol_tam); self.yol_et.setText(self._yol_tam); self.yol_et.show(); self.geri.show()
        else:
            self.baslik.setText(b); self.yol_et.hide(); self.geri.setVisible(False); self._yol_tam = ""
        for c in self.cipler.values(): c._anahtar = None          # yol uzunluğu değişti: çipler yeniden sığdırılır
        self._cipleri_yaz(zorla=True)

    def _menu_sec(self):
        akt = {"ana": "ana", "olaylar": "olaylar", "olay_detay": "olaylar", "oto_edit": "oto_edit", "youtube": "youtube", "gecmis": "gecmis", "ayarlar": "ayarlar"}.get(self.mevcut)
        for k, b in self.nav.items(): b.setChecked(k == akt)
        ad = self.mevcut_param.get("ad") if self.mevcut == "yayinci" else None
        for k, b in self.yay_satir.items(): b.setChecked(k == ad)

    # ------------------------------------------------------------ menü içeriği
    def _yayincilar_kur(self, l):
        for b in self.yay_satir.values(): b.setParent(None); b.deleteLater()
        self.yay_satir = {}
        for slug in l:
            b = YayinciSatiri(slug); b.clicked.connect(lambda _=False, s=slug: self.yayinciya_git(s)); b.dar_ata(self._menu_dar); self.yay_v.insertWidget(self.yay_v.count() - 1, b); self.yay_satir[slug] = b
        self._menu_sec(); self._menu_degerleri()

    def _menu_degerleri(self):
        for slug, b in self.yay_satir.items():
            yd = self.depo.yd(slug)
            b.ayarla(self.depo.canli_mi(slug), self.depo.mesaj_dk(slug), bool(yd and yd.sessiz))

    def _olay_sayisi(self, l):
        yeni = [o for o in self.depo.bugun_olaylar() if not o.etiket]
        self.nav["olaylar"].sayi_ata(len(yeni))

    def _ist(self, i): self._menu_degerleri(); self._cipleri_yaz()

    # ------------------------------------------------------------ durum çipleri
    def _durum(self, d):
        self._menu_degerleri(); self._cipleri_yaz(); self._tepsi_yaz()
        if not getattr(self, "_baslangic_yapildi", False) and d is not None:
            self._baslangic_yapildi = True
            self._bekci_calistir("acilis")          # ayar açıksa (varsayılan) servis bekçisi dinlemeyi başlatır; kullanıcı kapattıysa dokunmaz

    # ------------------------------------------------------------ bekçi (kendiliğinden başlat / onar)
    def _bekci_modulu(self):
        """Test/taklitte gerçek süreç başlatılmaz (OLAYANI_BEKCI=0 ya da taklit); testler bu metodu sahtesiyle değiştirir."""
        if getattr(self.depo, "taklit", False) or os.environ.get("OLAYANI_BEKCI") == "0": return None
        from olayani import bekci
        return bekci

    def _bekci_kur(self):
        self._bekci_calisiyor = False
        self._bekci_t = QTimer(self); self._bekci_t.setInterval(30000); self._bekci_t.timeout.connect(lambda: self._bekci_calistir("tik")); self._bekci_t.start()

    def _bekci_calistir(self, ne):
        b = self._bekci_modulu()
        if b is None or getattr(self, "_bekci_calisiyor", False): return
        self._bekci_calisiyor = True
        def is_(): return getattr(b, ne)()
        def ok(r):
            self._bekci_calisiyor = False
            if not shiboken6.isValid(self): return
            if isinstance(r, dict) and r.get("eylem") == "baslatildi" and ne == "tik": self._bekci_karti()
            if isinstance(r, dict) and r.get("eylem") == "baslatildi": self.depo._durum_yokla() if hasattr(self.depo, "_durum_yokla") else None
        def hata(e): self._bekci_calisiyor = False
        arka_plan(is_, ok=ok, hata=hata)

    def _bekci_karti(self):
        m = self.merkez
        if m is not None and hasattr(m, "toasts"): m.toasts.goster("bilgi", "Dinleyici kendiliğinden yeniden başlatıldı", sure=6000, anahtar="bekci")
        else: self.toast("bilgi", "Dinleyici kendiliğinden yeniden başlatıldı", "")

    def _dinleme_suresi(self):
        d = self.depo.durum
        return B.sure(time.time() - d.baslangic_zamani) if d and d.baslangic_zamani and d.durum == "calisiyor" else ""

    def _cipleri_yaz(self, *_, zorla=False):
        if not zorla and self.isMinimized(): return          # küçültülmüşken üst çubuk çizilmez; dönünce _geri_geldi yazar
        d = self.depo.durum; ist = self.depo.ist; dar = self._icerik_gen() < 1100
        c = self.cipler
        if d is None:
            c["dinleyici"].ayarla("Dinleyici…", "bilgi"); c["tunel"].ayarla("Bağlantı…", "bilgi", kisa="Bağlantı")
        else:
            ds = d.durum
            if ds == "calisiyor":
                s = self._dinleme_suresi(); c["dinleyici"].ayarla("Dinliyor" + (f" · {s}" if s and not dar else ""), "canli", f"Dinleyici çalışıyor. {s}")
            elif ds == "aciliyor": c["dinleyici"].ayarla("Açılıyor…", "bilgi")
            elif ds == "hata": c["dinleyici"].ayarla("Hata", "hata", d.hata_mesaji or d.mesaj, "x-circle")
            elif ds == "yanit_vermiyor": c["dinleyici"].ayarla("Yanıt vermiyor", "uyari", d.mesaj, "alert-triangle")
            else: c["dinleyici"].ayarla("Kapalı", "kapali", "Dinleyici kapalı; bu sürede gelen mesajlar kaydedilmez. Başlatmak için tıkla.")
            self._baglanti_cipi_yaz(d, dar)
            canli_y = [y for y in d.yayincilar if y.canli]
            if d.ag_durumu == "yok": c["kick"].ayarla("Kick" + (" yok" if dar else " · Ulaşılamıyor"), "hata", "Kick'e ulaşılamıyor.", "x-circle")
            elif ds != "calisiyor": c["kick"].ayarla("Kick" + (" dinlenmiyor" if dar else " · Dinlenmiyor"), "kapali", "Kick'ten mesaj alınmıyor çünkü dinleyici kapalı. Dinlemeyi başlatınca mesajlar gelmeye başlar.")
            elif canli_y and all(y.sessiz for y in canli_y):
                dk = max([y.sessiz_dk or 2 for y in canli_y]); c["kick"].ayarla("Kick" + (" sessiz" if dar else f" · {dk} dk sessiz"), "uyari", f"Canlı yayıncılardan {dk} dk'dır mesaj gelmiyor.", "alert-triangle")
            else: c["kick"].ayarla("Kick" + (" dinleniyor" if dar else " · Mesaj geliyor"), "canli", "Kick'ten mesajlar geliyor; bağlantı sağlıklı.")
        self._kesit_cipi_yaz(dar)
        self._onizleme_cipi_yaz(dar)
        if ist:
            g = ist.genel; kay = g.kayip_orani
            c["mesaj"].ayarla(f"Bugün {B.kisa_sayi(g.mesaj_bugun_disk)} mesaj", "normal", "Bütün yayıncılar, bugün. Kaydedilen toplam. Dinleyici kapalıyken gelenler dahil değildir.", "message-square", kisa=B.kisa_sayi(g.mesaj_bugun_disk))
            ton, ik = ("hata", "x-circle") if kay > .05 else (("uyari", "alert-triangle") if kay > .01 else ("kapali", None))
            c["kayip"].ayarla(f"Kayıp mesaj {B.yuzde_kisa(kay)}", ton, "Kick'in bize ulaştıramadığı tahmini mesaj oranı. %1'in altı normaldir.", ik, kisa=B.yuzde_kisa(kay))
            c["istatistik"].ayarla(f"Bugün {B.kisa_sayi(g.mesaj_bugun_disk)} mesaj", "normal", f"Bütün yayıncılar, bugün: {B.sayi(g.mesaj_bugun_disk)} mesaj · Kayıp mesaj oranı {B.yuzde_kisa(kay)} (Kick'in bize ulaştıramadığı tahmini oran).", "message-square", kisa=B.kisa_sayi(g.mesaj_bugun_disk))
        else:
            c["mesaj"].ayarla("Bugün … mesaj", "normal"); c["kayip"].ayarla("Kayıp mesaj …", "kapali"); c["istatistik"].ayarla("Bugün … mesaj", "normal")
        cok = self.width() < MENU_DAR_ESIK          # 800 px pencere: yalnız Dinleyici, Tünel, Kesit çipi; kalanlar "⋯" menüsünde
        self._cok_dar = cok
        for x in c.values():
            if x._cok_dar != cok: x._cok_dar = cok; x._uygula()
        if cok:
            din = c["dinleyici"]
            if not din._m.startswith(("Dinleyici", "Yanıt")):
                din._m = "Dinleyici açık" if din._m.startswith("Dinliyor") else "Dinleyici " + din._m[:1].lower() + din._m[1:]; din._k = din._m
                din._uygula()
        # menü alt
        if d:
            nok = {"calisiyor": T.CANLI, "aciliyor": T.BILGI, "hata": T.HATA_CERCEVE, "yanit_vermiyor": T.UYARI}.get(d.durum, T.KAPALI)
            self.alt_nokta.setStyleSheet(f"background:{nok}; border-radius:5px;")
            self.alt_a.setText({"calisiyor": "Dinleyici çalışıyor", "aciliyor": "Açılıyor…", "hata": "Dinleyici hata verdi", "yanit_vermiyor": "Yanıt vermiyor"}.get(d.durum, "Dinleyici kapalı"))
            sr = self._dinleme_suresi() if d.durum == "calisiyor" else ""
            self.alt_b.setText(sr); self.alt_b.setVisible(bool(sr) and not self._menu_dar)
        self._ust_sigdir()

    # ------------------------------------------------------------ v3: menü daralması, bağlantı çipi
    _menu_dar = False
    def _icerik_gen(self):
        return self.width() - (MENU_DAR if self._menu_dar else T.MENU_GENISLIK)

    def _menu_uygula(self):
        dar = self.width() < MENU_DAR_ESIK
        if dar == self._menu_dar and self.menu.width() == (MENU_DAR if dar else T.MENU_GENISLIK): return
        self._menu_dar = dar; self.menu.setFixedWidth(MENU_DAR if dar else T.MENU_GENISLIK)
        for b in self.nav.values(): b.dar_ata(dar)
        for b in self.yay_satir.values(): b.dar_ata(dar)
        self.menu_ad.setVisible(not dar); self.yay_baslik.setVisible(not dar); self.menu_ust.setContentsMargins(18 if dar else 16, 0, 16, 0)
        self.alt_a.setVisible(not dar); self.alt_b.setVisible(not dar and bool(self.alt_b.text()))
        self.alt_dugme.layout().setContentsMargins(27 if dar else 16, 0, 8, 0)
        self.alt_dugme.setToolTip("Dinleyici durumu" if dar else "")
        for c in self.cipler.values(): c._anahtar = None
        self._cipleri_yaz(zorla=True)

    def _baglanti_oku(self):
        """Bağlantı durumu servisten (ağsız, hızlı) iş parçacığında; yoksa mevcut tünel durumuna düşülür."""
        if self._bag_bekle or self.isMinimized(): return
        fn = getattr(self.depo.sv, "baglanti_durumu", None)
        if fn is None:
            if getattr(self.depo, "taklit", False):
                self._bag = {"saglayici": "ngrok", "sabit_mi": True, "adres": "https://ornek-adres.ngrok-free.dev/kick/webhook", "tunel_acik": True, "abonelik_ok": True,
                             "uyari_turu": None, "panelde_guncelle": None}
            return
        self._bag_bekle = True
        def ok(r):
            self._bag_bekle = False
            if not shiboken6.isValid(self): return
            if isinstance(r, dict) and r != self._bag: self._bag = r; self._cipleri_yaz(zorla=True)
        arka_plan(fn, ok=ok, hata=lambda e: setattr(self, "_bag_bekle", False))

    def _baglanti_cipi_yaz(self, d, dar):
        """Durum (açık/açılıyor/hata/kapalı/adres değişti) tünel durumundan, sağlayıcı + sabit/değişken bilgisi servis.baglanti_durumu()'ndan (yoksa tünel durumundan)."""
        c = self.cipler["tunel"]; b = self._bag or {}; K = "Bağlantı"; tn, ad = d.tunel, d.adres
        sag = b.get("saglayici") or (getattr(tn, "saglayici", None) if tn else None)
        sabit = bool(b["sabit_mi"]) if "sabit_mi" in b else sag in ("ngrok", "posta"); ad_s = {"posta": "Sabit adres", "ngrok": "ngrok", "cloudflared": "Geçici adres"}.get(sag, sag or "")
        from .ekranlar.bant import kota_metni
        kota = kota_metni(d)
        if kota: c.ayarla(K + " · günlük sınır doldu", "hata", kota, "x-circle", kisa=K)
        elif (ad and ad.degisti and sag != "posta") or b.get("panelde_guncelle"):          # sabit adreste (posta) "adres değişti" hiç çıkmaz
            c.ayarla(f"{K} · adres değişti", "uyari", b.get("uyari") or "Webhook adresi değişti. Kick'e yeni adresi girmelisin.", "alert-triangle", kisa=K)
        elif (tn and tn.durum == "hata") or b.get("uyari_turu") == "tunel_hata":
            c.ayarla(K + " · hata", "hata", (tn.hata_mesaji or tn.mesaj) if tn and tn.durum == "hata" else (b.get("uyari") or "Bağlantı açılamadı."), "x-circle", kisa=K)
        elif tn and tn.durum in ("aciliyor", "yeniden_aciliyor"): c.ayarla(K + " · açılıyor…", "bilgi", "Bağlantı açılıyor.", kisa=K)
        elif tn and tn.durum == "calisiyor":
            if not ad_s: c.ayarla(K + " · açık", "canli", "Bağlantı açık.", kisa=K)
            elif sabit: c.ayarla(f"{K} · Sabit adres" if sag == "posta" else f"{K} · {ad_s} (sabit)", "canli", "Adres hiç değişmez.", kisa=K)
            else: c.ayarla(f"{K} · {ad_s} (değişken)", "uyari", "Adres her açılışta değişebilir; değişirse Kick paneline yeniden girmelisin.", kisa=K)
        else: c.ayarla(K + " · kapalı", "hata", b.get("uyari") or "Bağlantı kapalı; Kick mesajları ulaşamaz.", "x-circle", kisa=K)

    def _kesit_cipi_yaz(self, dar):
        m = self.kesit.motor; k = self.kesit.kuyruk; c = self.cipler["kesit"]
        dk = max(1, int((m.engel_bitis - time.time()) / 60 + .99)) if m.engel_bitis else 30
        kisa = "Kesit"
        if m.durum == "iniyor":
            y = int((k.aktif or {}).get("yuzde", 0) or 0); c.ayarla(f"Kesit · İniyor %{y}", "bilgi", "Kesit iniyor.", "download"); kisa = f"Kesit %{y}"
        elif m.durum == "bekliyor_engel": c.ayarla(f"Kesit · Engel · {dk} dk", "uyari", "Kick indirmeyi engelledi. Kibar kalmak için bekleniyor.", "shield-alert"); kisa = f"Kesit {dk} dk"
        elif m.durum == "duraklatildi": c.ayarla("Kesit · Duraklatıldı" + ("" if m.neden == "kullanici" else ": " + {"engel3": "engel", "disk": "disk"}.get(m.neden, "")), "uyari", m.neden_metni or "Otomatik kesit duraklatıldı.", "pause"); kisa = "Kesit ⏸"
        elif m.durum == "hata": c.ayarla("Kesit · Hata", "hata", m.neden_metni or "Kesit motoru çalışmıyor.", "x-circle"); kisa = "Kesit !"
        elif m.durum == "kapali": c.ayarla("Kesit · Kapalı", "kapali", "Otomatik kesit kapalı."); kisa = "Kesit ✕"
        else: c.ayarla("Kesit · Çalışıyor", "canli", "Otomatik kesit çalışıyor.")
        c._k = kisa; c._uygula()

    # üst çubuk kısalma sırası: en az önemli önce (önce kısa metin, sonra yalnız ikon)
    _KISALMA = ("istatistik", "mesaj", "kayip", "kick", "tunel", "kesit", "onizleme", "dinleyici")

    def _ust_sigdir(self):
        """Üst çubukta çakışma olmasın: çipler önce kısa metne, sonra yalnız ikona geçer (tam metin ipucunda);
        kalan yer breadcrumb'a verilir ve sonu '…' ile kısaltılır."""
        c = self.cipler; yol = self.yol_et
        if getattr(self, "_sigdirma", False): return
        self._sigdirma = True
        try:
            # Görünürlük önce HESAPLANIR, en sonda bir kez uygulanır: göster-gizle-göster yapılırsa komşu çipler bir kare yer değiştirip geri gelir.
            kd = getattr(self, "_cok_dar", False); dar = self._icerik_gen() < 1100
            gor = [k for k in self._KISALMA if (k in ("dinleyici", "tunel", "kesit") if kd else k not in (("mesaj", "kayip") if dar else ("istatistik",)))]
            daha = kd
            sabit = 24 * 2 + 8 * (len(gor) + 2) + 36 + (48 if daha else 0) + (44 if not self.geri.isHidden() else 0) + self.baslik.sizeHint().width()
            avail = self._icerik_gen() - sabit
            tam = self._yol_tam if not yol.isHidden() or self._yol_tam else ""
            cok = getattr(self, "_cok_dar", False) and bool(tam)
            if cok: tam = tam.split(" › ")[-1].lstrip("› ")          # dar: yalnız geri oku + son öğe (yayıncı adı / #sıra); tam yol ipucunda
            self.baslik.setVisible(not cok)
            if cok: avail += self.baslik.sizeHint().width() + 8
            ister = (80 if kd else 120) if tam else 0       # breadcrumb'a en az bu kadar yer kalsın
            modlar = {k: 0 for k in gor}
            kul = lambda: sum(c[k].genislik_mod(modlar[k]) for k in gor)
            if not kd and "istatistik" in gor and kul() + ister > avail:        # önce İstatistik "⋯" menüsüne girer (v3.8); diğer çipler tam metinde kalır
                gor.remove("istatistik"); modlar.pop("istatistik", None); avail += 8
                if not daha: daha = True; avail -= 48
            for hedef in ((1,) if kd else (1, 2)):
                for k in gor:
                    if kul() + ister <= avail: break
                    modlar[k] = hedef
            if kd:                                           # çok dar: sığmayan çip noktaya inmez, "⋯" menüsüne taşınır (Kesit, sonra Tünel)
                for k in ("kesit", "tunel"):
                    if kul() + ister > avail and k in gor:
                        gor.remove(k); modlar.pop(k, None)
            for k in gor: c[k].mod_ata(modlar[k])
            for k, x in c.items():
                if x.isHidden() == (k in gor): x.setVisible(k in gor)
            if self.daha.isHidden() == daha: self.daha.setVisible(daha)
            if tam:
                b = avail - kul(); fm = yol.fontMetrics()
                yol.setText(fm.elidedText(tam, Qt.ElideRight, max(40, b - 8)) if b >= 40 else ""); yol.setToolTip(self._yol_tam); yol.setVisible(b >= 40)
        finally:
            self._sigdirma = False

    # ------------------------------------------------------------ önizleme çipi (tasarım §17.4)
    def _onizleme_kur(self):
        """Köprü sinyalleri + ilk okuma. Köprü pasif olsa da servis ayar/sayaç okuması (ağsız) yapılır."""
        from .ortak.onizleme_kopru import kopru
        self._onz_ayar = {"kapali": False, "gunluk_sinir_mb": None}; self._onz_kul = {}; self._onz_sinir_bildirildi = False; self._onz_bekle = False
        try:
            k = kopru(self.depo); self._onz_kopru = k
            k.kullanim_degisti.connect(self._onz_kullanim); k.ayar_degisti.connect(self._onz_ayar_geldi); k.sinir_doldu.connect(self._onz_sinir_toast)
            self._onz_ayar.update(k.ayar); self._onz_kul = dict(k.kullanim)
        except Exception: self._onz_kopru = None
        SN.durum.degisti.connect(lambda _a: self._onizleme_cipi_yaz(self._icerik_gen() < 1100) if shiboken6.isValid(self) else None)
        self._onz_t = QTimer(self); self._onz_t.timeout.connect(self.onizleme_cipi_yenile); self._onz_t.start(15000)
        QTimer.singleShot(0, self.onizleme_cipi_yenile)

    def onizleme_cipi_yenile(self):
        """Ayar + günlük sayaç servisten (arka planda) okunur."""
        if self._onz_bekle: return
        self._onz_bekle = True
        taklit = bool(getattr(self.depo, "taklit", False)); sn_surum = SN.surum()
        def is_():
            try:
                if taklit: tr = {"tarama_mb": 120, "sinir_mb": 3000}
                else:
                    from olayani.gecmis import api as _g
                    tr = _g.veri_bugun()
            except Exception: tr = None
            try: sn = self.depo.sv.sinirlar_oku()
            except Exception: sn = None
            return self.depo.sv.onizleme_ayar_oku(), self.depo.sv.onizleme_kullanim(), tr, sn
        def ok(r):
            self._onz_bekle = False
            if not shiboken6.isValid(self): return
            if isinstance(r[0], dict): self._onz_ayar.update(r[0])
            if isinstance(r[1], dict): self._onz_kul = dict(r[1])
            if isinstance(r[2], dict): self._tarama = dict(r[2])
            if isinstance(r[3], dict): SN.okundu(r[3].get("acik", False), sn_surum)
            self._onizleme_cipi_yaz(self._icerik_gen() < 1100)
        def hata(e): self._onz_bekle = False
        arka_plan(is_, ok=ok, hata=hata)

    def _onz_kullanim(self, k):
        self._onz_kul = dict(k); self._onizleme_cipi_yaz(self._icerik_gen() < 1100)
    def _onz_ayar_geldi(self, a):
        self._onz_ayar.update(a); self._onizleme_cipi_yaz(self._icerik_gen() < 1100)

    def _onz_sinir_toast(self):
        if self._onz_sinir_bildirildi: return
        self._onz_sinir_bildirildi = True
        m = self.merkez
        eylem = [("Ayarlar'a git", lambda: self.gezin("ayarlar", bolum="onizleme"))]
        if m is not None and hasattr(m, "toasts"):
            m.toasts.goster("uyari", "Günlük önizleme sınırı doldu. Chat ve kesit çalışmaya devam ediyor.", eylem, baslik="Günlük önizleme sınırı doldu", anahtar="onizleme_sinir")
        else: self.toast("uyari", "Günlük önizleme sınırı doldu", "Chat ve kesit çalışmaya devam ediyor.", eylem)

    def _onizleme_cipi_yaz(self, dar):
        """Veri çipi (v3.8): 'Bugün önizleme X MB · tarama Y MB'. Sınıra yaklaşınca turuncu, dolunca bordo."""
        c = self.cipler.get("onizleme")
        if c is None: return
        a, k, tr = self._onz_ayar, self._onz_kul, getattr(self, "_tarama", None) or {}
        mb = int(round(float(k.get("bugun_mb", 0) or 0))); sinir = float(k.get("sinir_mb", 0) or 0) or float(a.get("gunluk_sinir_mb") or 0)
        nk = lambda x: f"{int(x):,}".replace(",", ".")
        tmb = int(round(float(tr.get("tarama_mb", 0) or 0))); tsin = float(tr.get("sinir_mb", 0) or 0)
        dolu = bool(k.get("doldu") or k.get("durdu")) and not a.get("kapali")
        if not SN.acik(): sinir = tsin = 0.0; dolu = False        # genel sınırlar kapalı: sayaç görünür, sınır/uyarı yok
        if not dolu: self._onz_sinir_bildirildi = False
        elif not self._onz_sinir_bildirildi: self._onz_sinir_toast()
        t_dolu = bool(tsin and tmb >= tsin); t_yakin = bool(tsin and tmb >= .8 * tsin)
        ipucu = (f"Bugün önizleme {nk(mb)} MB · tarama {nk(tmb)} MB.\nÖnizleme sınırı: {nk(sinir) + ' MB' if sinir else 'yok'} · "
                 f"Tarama sınırı: {(f'{tsin / 1000:g} GB' if tsin >= 1000 else f'{nk(tsin)} MB') if tsin else 'yok'}. "
                 + ("Sıfırlanma: gece 00:00. Ayar için tıkla." if SN.acik() else "İndirme ve veri sınırları kapalı (Ayarlar → Sınırlar)."))
        c.cerceve_uyari(False)
        on = "Önizleme kapalı" if a.get("kapali") else (f"Önizleme {nk(mb)} MB" if dar else f"Bugün önizleme {nk(mb)} MB")
        tam = f"{on} · tarama {nk(tmb)} MB"; kisa = f"{nk(mb)} / {nk(tmb)} MB" if not a.get("kapali") else f"{nk(tmb)} MB"
        if t_dolu: c.ayarla("Tarama sınırı doldu" if not dar else "Tarama sınırı doldu", "hata", ipucu + "\nGünlük tarama sınırı doldu; yarın devam eder. Chat ve kesit etkilenmez.", "gauge", kisa="Sınır doldu")
        elif dolu: c.ayarla("Önizleme durdu · sınır doldu" if not dar else "Sınır doldu", "uyari", ipucu + "\nGünlük önizleme sınırı doldu; yarın 00:00'da yeniden başlar. Chat ve kesit etkilenmez.", "gauge", kisa="Sınır doldu"); c.cerceve_uyari(True)
        else: c.ayarla(tam, "uyari" if (t_yakin or (sinir and mb >= .8 * sinir)) else "normal", ipucu, "eye-off" if a.get("kapali") else "eye", kisa=kisa)
        self._ust_sigdir()

    def _ilk_acilis(self):
        """İlk açılışta sihirbaz (v3.5). Engellemez (pencereye bağlı, kapatılabilir); testlerde/taklitte OLAYANI_SIHIRBAZ=1 ile açılır."""
        try:
            ort = os.environ.get("OLAYANI_SIHIRBAZ")
            if ort == "0" or not shiboken6.isValid(self): return
            if ort != "1" and (getattr(self.depo, "taklit", False) or "pytest" in sys.modules or os.environ.get("QT_QPA_PLATFORM") == "offscreen"): return
            from . import sihirbaz
            if sihirbaz.ilk_acilis_gerekli(): sihirbaz.sihirbazi_ac(self, ilk=True)
        except Exception as e:
            print(f"[sihirbaz] açılamadı: {e}", file=sys.stderr)

    def olay_ac_arg(self, arg):
        """`--olay <tarih>/<no>` (bildirim eylemi): pencereyi öne getirir, olayın detayını açar."""
        try:
            tarih, no = arg.split("/"); self.one_getir(); self.gezin("olay_detay", tarih=tarih, no=int(no), sekme="taslak")
        except Exception: pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "nav"): self._menu_uygula()
        if not hasattr(self, "_boyut_t"):                       # yeniden düzen birleştirilir: sürükleme sırasında ağır iş yok
            self._boyut_t = QTimer(self); self._boyut_t.setSingleShot(True); self._boyut_t.setInterval(30); self._boyut_t.timeout.connect(self._boyut_degisti)
        self._boyut_t.start()
        self._zil_yerlestir()
    def _boyut_degisti(self):
        if not shiboken6.isValid(self) or self.isMinimized(): return
        for c in self.cipler.values(): c._anahtar = None          # genişlik değişti: çipler yeniden yazılsın
        self._cipleri_yaz(zorla=True)
    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange and not self.isMinimized():     # küçültülmüşten dönüş: ertelenen her şey bir kez yenilenir
            QTimer.singleShot(0, self._geri_geldi)
        elif e.type() == QEvent.WindowStateChange and self.isMinimized():       # küçültüldü: boşta bellek işletim sistemine iade
            QTimer.singleShot(1500, bellek_iade)
    def _bellek_bakimi(self):
        self._sayfa_birak(); bellek_iade()

    def _geri_geldi(self):
        if not shiboken6.isValid(self): return
        from .ortak.gorunur import hepsini_bosalt
        hepsini_bosalt(); self._cipleri_yaz(zorla=True)
        s = self.sayfalar.get(self.mevcut)
        if s is not None:
            try: s.gorundu()
            except Exception: pass

    # ------------------------------------------------------------ paneller
    def _panel_ac(self, k):
        p = self.panel; p.temizle(); d = self.depo.durum; v = p.v
        def satir(a, b, mono=False):
            r = QHBoxLayout(); r.addWidget(etiket(a, "kucuk", T.YAZI2)); r.addStretch(1); r.addWidget(etiket(b, "mono" if mono else "kucuk")); w = QWidget(); w.setLayout(r); v.addWidget(w)
        if d is None: v.addWidget(etiket("Durum okunuyor…", "govde"))
        elif k in ("dinleyici", "istatistik") and k == "dinleyici":
            v.addWidget(etiket("Dinleyici", "baslik2"))
            if d.durum == "hata":
                kutu = QFrame(); kutu.setStyleSheet(f"background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; border-radius:8px;"); kv = QVBoxLayout(kutu)
                t = etiket(d.hata_mesaji or d.mesaj, "govde", T.HATA_YAZI); t.setWordWrap(True); kv.addWidget(t)
                if d.yeniden_deneme_sn: kv.addWidget(etiket(f"Kendiliğinden yeniden deneniyor ({d.yeniden_deneme_sn} sn sonra)", "kucuk", T.HATA_YAZI))
                v.addWidget(kutu)
            else:
                t = etiket(d.mesaj, "govde", T.YAZI2); t.setWordWrap(True); v.addWidget(t)
            if d.durum == "aciliyor":
                for ad, kod in (("Tünel", "tunel"), ("Kick aboneliği", "abonelik"), ("Dinleme", "dinleme")):
                    sira = ["tunel", "abonelik", "dinleme"]; i = sira.index(kod); a = sira.index(d.adim) if d.adim in sira else 0
                    v.addWidget(etiket(("✓ " if i < a else ("… " if i == a else "   ")) + ad, "govde", T.CANLI if i < a else (T.YAZI if i == a else T.YAZI3)))
            if d.durum == "calisiyor": satir("Çalışma süresi", self._dinleme_suresi())
            if d.sayac: satir("Geçerli mesaj", B.sayi(d.sayac.gecerli)); 
            b = self.dugme_dinleme(40); v.addWidget(b)
            if d.uyarilar:
                v.addWidget(Ayirac()); v.addWidget(etiket("SON UYARILAR", "mikro", T.YAZI3))
                for u in list(d.uyarilar)[-5:][::-1]:
                    r = etiket(f"{B.saat(u.zaman, False)}  {u.baslik}", "kucuk", T.YAZI2, elide=True); r.setToolTip(u.metin); v.addWidget(r)
        elif k == "tunel":
            self._baglanti_paneli(v, satir, d)
        elif k == "kesit":
            self._kesit_paneli(v)
        elif k == "kick":
            v.addWidget(etiket("Kick bağlantısı", "baslik2")); satir("Ağ", {"dogrudan": "Doğrudan", "proxy": "Proxy üzerinden", "yok": "Bağlantı yok"}.get(d.ag_durumu, "Bilinmiyor"))
            bt = Dugme("Bağlantıyı dene", "ikincil", "wifi", 36); self.test_et = etiket("", "kucuk", T.YAZI2); self.test_et.setWordWrap(True); v.addWidget(bt); v.addWidget(self.test_et)
            bt.clicked.connect(lambda: self._ag_test(bt))
        else:
            ist = self.depo.ist; v.addWidget(etiket("İstatistik", "baslik2"))
            if ist: satir("Bugün mesaj", B.kisa_sayi(ist.genel.bugun_mesaj)); satir("Kayıp (tahmini)", B.yuzde(ist.genel.kayip_orani)); satir("Bugün an", B.sayi(ist.genel.bugun_an_sayisi))
        p.goster(self.cipler.get(k) if self.cipler.get(k) and self.cipler[k].isVisible() else self.cipler["dinleyici"])

    def _baglanti_paneli(self, v, satir, d):
        """Bağlantı çipi paneli (v3.8): sağlayıcı, adres, sabit/değişken, son sağlık testi, abonelik, test + ayar düğmeleri."""
        from .ortak.bilesenler2 import KopyalaAlani
        b = self._bag or {}; tn = d.tunel; ad = {"posta": "Sabit adres", "ngrok": "ngrok", "cloudflared": "Geçici adres"}.get(b.get("saglayici"), None)
        v.addWidget(etiket("Bağlantı", "baslik2"))
        satir("Sağlayıcı", ad or "Henüz bağlı değil")
        adres = b.get("adres") or (tn.webhook_url if tn else None)
        if adres: v.addWidget(KopyalaAlani(adres))
        else:
            t = etiket("Bağlantı adresi henüz yok. Birkaç saniye içinde açılır; açılmazsa 'Bağlantıyı test et'e bas.", "kucuk", T.YAZI2); t.setWordWrap(True); v.addWidget(t)
        if b: satir("Adres", "Sabit, değişmez" if b.get("sabit_mi") else "Her açılışta değişebilir")
        if tn and tn.son_saglik: satir("Son sağlık testi", ("başarılı · " if tn.son_saglik.basarili else "başarısız · ") + B.goreli(tn.son_saglik.zaman))
        ab = b.get("abonelik_ok")
        satir("Kick aboneliği", "aktif" if ab else ("eksik, yenileniyor" if ab is False else "kontrol ediliyor"))
        if b.get("uyari"):
            t = etiket(b["uyari"], "kucuk", T.UYARI); t.setWordWrap(True); v.addWidget(t)
        h = QHBoxLayout(); ts = Dugme("Bağlantıyı test et", "ikincil", "refresh-cw", 36); ay = Dugme("Ayarlar → Bağlantı", "hayalet", None, 36)
        h.addWidget(ts); h.addWidget(ay); h.addStretch(1); v.addLayout(h)
        self.test_et = etiket("", "kucuk", T.YAZI2); self.test_et.setWordWrap(True); v.addWidget(self.test_et)
        ts.clicked.connect(lambda: self._adres_test(ts)); ay.clicked.connect(lambda: (self.panel.hide(), self.gezin("ayarlar", bolum="baglanti")))

    def _kesit_paneli(self, v):
        m = self.kesit.motor; k = self.kesit.kuyruk
        v.addWidget(etiket("Otomatik kesit", "baslik2"))
        def metin(t, renk=T.YAZI2):
            e = etiket(t, "govde", renk); e.setWordWrap(True); v.addWidget(e)
        bit = time.strftime("%H:%M", time.localtime(m.engel_bitis)) if m.engel_bitis else ""
        def dugme(ad, tur, fn):
            b = Dugme(ad, tur, None, 40 if tur == "birincil" else 36); b.clicked.connect(lambda: (self.panel.hide(), fn())); v.addWidget(b, 0, Qt.AlignLeft)
        def kes(fn, hata_baslik):
            arka_plan(fn, ok=lambda _: self.kesit.yenile(), hata=lambda e: self.toast("hata", hata_baslik, hata_metni(e)))
        from . import kesit_depo as KD
        if m.durum == "iniyor":
            a = k.aktif or {}
            metin(f"#{int(a.get('no', 0)):03d} {B.gosterim_adi(a.get('yayinci', ''))} iniyor: %{int(a.get('yuzde', 0))} · {B.sayi((a.get('hiz_bps', 0) or 0) / 1e6, 1)} MB/sn", T.YAZI)
            for x in (k.siradakiler or [])[:2]: metin(f"{x.get('sira', '')}. sıra  #{int(x.get('no', 0)):03d} {B.gosterim_adi(x.get('yayinci', ''))}")
            dugme("Duraklat", "ikincil", lambda: kes(KD.motor_duraklat, "Duraklatılamadı"))
            if a.get("no"): dugme("Olay detayı", "hayalet", lambda: self.olaya_git(a.get("tarih") or self.depo.sv.bugun(), int(a["no"])))
        elif m.durum == "bekliyor_engel":
            metin(f"Kick indirmeyi engelledi. Kibar kalmak için 30 dk bekleniyor ({bit}'ye kadar). Sonra kendiliğinden denenir.")
        elif m.durum == "duraklatildi":
            if m.neden == "kullanici": metin(f"Otomatik kesit duraklatıldı. Kuyrukta {m.bekleyen_sayi} kesit bekliyor.")
            else: metin("Kick 3 kez art arda engelledi, otomatik kesit duraklatıldı. Chat dinleme etkilenmedi. Engel sürüyorsa tekrar engellenebilirsin; biraz bekleyebilirsin." if m.neden == "engel3" else (m.neden_metni or "Otomatik kesit duraklatıldı."))
            dugme("Devam Et", "birincil", lambda: kes(KD.motor_devam, "Devam edilemedi"))
        elif m.durum == "hata":
            metin(f"Kesit motoru çalışmıyor: {m.neden_metni or 'bilinmeyen sorun'}.")
            dugme("Tekrar Dene", "ikincil", lambda: kes(KD.kesit_motoru_baslat, "Başlatılamadı"))
        elif m.durum == "kapali":
            metin("Otomatik kesit kapalı. Olaylar kaydedilir; kesiti elle ekleyebilirsin.")
            dugme("Ayarlar'dan Aç", "ikincil", lambda: self.gezin("ayarlar", bolum="kesit"))
        else:
            metin("Otomatik kesit çalışıyor. Yeni olaylar kendiliğinden iner.")
            metin(f"{SN.saat_metni(k.saat_kullanim, k.saat_sinir)} · Bugün {k.bugun_inen} kesit")
            dugme("Duraklat", "ikincil", lambda: kes(KD.motor_duraklat, "Duraklatılamadı"))

    def dugme_dinleme(self, boyut=40):
        """Dinlemeyi Başlat / Durdur düğmesi (şerit ve panelde aynı). Durdurma onay ister. Durum değişince kendini günceller."""
        b = Dugme("", "birincil", "play", boyut); self._dugme_guncelle(b); self.depo.durum_degisti.connect(lambda *_: self._dugme_guncelle(b)); self.depo.islem_bitti.connect(lambda *_: self._dugme_guncelle(b))
        b.clicked.connect(self.dinleme_degistir); return b

    def _dugme_guncelle(self, b):
        try:
            d = self.depo.durum; mesgul = self.depo.islemde.get("baslat") or self.depo.islemde.get("durdur"); calis = bool(d and d.calisiyor)
            if mesgul and not b._spin: b.yukleniyor(True)
            elif not mesgul and b._spin: b.yukleniyor(False)
            if mesgul: return
            b._tur = "ikincil" if calis else "birincil"; b.setProperty("tur", b._tur); b.style().unpolish(b); b.style().polish(b)
            b.metin_ata("Dinlemeyi Durdur" if calis else ("Tekrar Dene" if d and d.durum == "hata" else "Dinlemeyi Başlat")); b.ikon_ata("square" if calis else "play"); b.setEnabled(True)
        except RuntimeError: pass

    def dinleme_degistir(self):
        d = self.depo.durum
        if d and d.calisiyor and d.durum != "hata":
            if onay_sor(self, "Dinleme durdurulsun mu?", "Dinleme durursa o sürede gelen mesajlar kaydedilmez. Durdurulsun mu?", "Durdur", "Vazgeç", tehlikeli=True):
                self.depo.dinlemeyi_durdur()
        elif d and d.durum == "hata": self.depo.tekrar_dene()
        else: self.depo.dinlemeyi_baslat()

    def _adres_test(self, b):
        b.yukleniyor(True); self.test_et.setText("Adres dışarıdan deneniyor…")
        def ok(r):
            b.yukleniyor(False); self.test_et.setText(f"Adres çalışıyor ({r.ms} ms)." if r.tamam else f"Adres yanıt vermiyor. {r.hata or ''}")
        arka_plan(self.depo.sv.adres_kontrol, ok=ok, hata=lambda e: (b.yukleniyor(False), self.test_et.setText(hata_metni(e))))
    def _ag_test(self, b):
        b.yukleniyor(True); self.test_et.setText("Kick'e bağlanılıyor…")
        def ok(r):
            b.yukleniyor(False); self.test_et.setText(f"Bağlantı iyi ({r.ms} ms, {'proxy' if r.ag_durumu == 'proxy' else 'doğrudan'})." if r.tamam else f"Kick'e ulaşılamadı. Telefon proxy'sinin açık olduğundan emin ol. {r.hata or ''}")
        arka_plan(self.depo.sv.ag_testi, ok=ok, hata=lambda e: (b.yukleniyor(False), self.test_et.setText(hata_metni(e))))

    def _islem_bitti(self, ad, ok, mesaj):
        if ad in ("baslat", "durdur", "tunel"):
            self.toast("basari" if ok else "hata", mesaj if ok else "İşlem tamamlanamadı", "" if ok else mesaj)

    # ------------------------------------------------------------ zil / toast
    def _zil_say_yedek(self): return len(self.depo.bildirimler) if self.merkez is None else 0
    def _zil_sayi(self, n):
        if self.merkez is not None and not isinstance(n, int): return
        n = int(n or 0); self.zil_sayi.setText("99+" if n > 99 else str(n)); self.zil_sayi.setVisible(n > 0); self.zil_sayi.adjustSize(); self._zil_yerlestir()
        self.zil.setIcon(ikon("bell-ring" if n else "bell", 18, T.YAZI))
    def _daha_menusu(self):
        """Dar pencerede sığmayan durum çipleri: tam metin + renkli nokta; satıra tıklayınca ilgili panel/ayar açılır."""
        from PySide6.QtGui import QPixmap
        m = QMenu(self)
        m.setStyleSheet(f"QMenu{{background:{T.YUKSELTILMIS}; color:{T.YAZI}; border:1px solid {T.CIZGI_GUCLU}; padding:6px;}} QMenu::item{{padding:8px 14px; border-radius:6px;}} QMenu::item:selected{{background:{T.HOVER};}}")
        renkler = {"canli": T.CANLI, "kapali": T.KAPALI, "bilgi": T.BILGI, "uyari": T.UYARI, "hata": T.HATA_CERCEVE, "normal": T.YAZI2}
        for k in ("onizleme", "kick", "istatistik", "kayip", "tunel", "kesit"):
            c = self.cipler[k]
            if not c._m or (k in ("tunel", "kesit") and not c.isHidden()): continue
            pm = QPixmap(14, 14); pm.fill(Qt.transparent); q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing); q.setPen(Qt.NoPen); q.setBrush(QColor(renkler.get(c._ton, T.KAPALI))); q.drawEllipse(2, 2, 10, 10); q.end()
            a = m.addAction(QIcon(pm), c._m); a.setToolTip(c.toolTip())
            a.triggered.connect((lambda _=False: self.gezin("ayarlar", bolum="onizleme")) if k == "onizleme" else (lambda _=False, k=k: self._panel_ac(k)))
        m.exec(self.daha.mapToGlobal(self.daha.rect().bottomRight()) - QPoint(m.sizeHint().width(), -4))

    def _zil_yerlestir(self): self.zil_sayi.move(self.zil.width() - self.zil_sayi.width() - 2, 0)
    def bildirimleri_ac(self):
        if self.merkez and hasattr(self.merkez, "cekmeceyi_ac"): self.merkez.cekmeceyi_ac()
        else: self.toast("bilgi", "Bildirimler", "Bildirim çekmecesi henüz hazır değil.")
    def toast(self, tur, baslik, metin="", eylemler=None):
        """tur: basari|bilgi|uyari|hata|an. F2'nin BildirimMerkezi'ne iletir; yoksa sessizce yazar."""
        if self.merkez and hasattr(self.merkez, "toast"):
            try: self.merkez.toast(tur, baslik, metin, eylemler); return
            except Exception: pass
        print(f"[{tur}] {baslik} {metin}", file=sys.stderr)

    # ------------------------------------------------------------ kısayollar, tepsi, kapanış
    def _kisayollar(self):
        def k(tus, fn): s = QShortcut(QKeySequence(tus), self); s.setContext(Qt.WindowShortcut); s.activated.connect(fn)
        for i, kod in enumerate(("ana", "olaylar", "oto_edit", "youtube", "gecmis", "ayarlar"), 1): k(f"Ctrl+{i}", lambda kod=kod: self.gezin(kod))
        k("Ctrl+Return", self.dinleme_degistir); k("Ctrl+Enter", self.dinleme_degistir); k("Ctrl+B", self.bildirimleri_ac)
        k("F5", self.depo.yenile); k("Alt+Left", self.geri_git); k("Ctrl+Q", self.close)
        k("Esc", self._esc)

    def _esc(self):
        from .ortak.tam_ekran import esc_isle
        if esc_isle(): return                      # tam ekrandan çık (Yayıncı Detay / Olay Detay oynatıcıları)
        c = getattr(self.merkez, "cekmece", None) if self.merkez else None
        if c is not None and getattr(c, "_acik", False): c.kapat(); return
        self.panel.hide()

    def _baslangic_ayari(self, anahtar, varsayilan):
        try: return bool((self.depo.sv.ayarlari_oku().baslangic or {}).get(anahtar, varsayilan))
        except Exception: return varsayilan

    def _arka_planda_mi(self):
        """X'e basınca tepsiye mi inilir? Ayar açıkça kapatılmadıysa EVET (Steam gibi). servis varsayılanı False olduğundan config.yaml'a doğrudan bakılır."""
        try:
            import yaml
            ham = yaml.safe_load((PROJE / "config.yaml").read_text(encoding="utf-8")) or {}
            b = ham.get("baslangic") or {}
            if "arka_planda" in b: return bool(b["arka_planda"])
        except Exception: pass
        return True

    def _tepsi_kur(self):
        self.tepsi = None; self._kapaniyor = False
        if not QSystemTrayIcon.isSystemTrayAvailable(): return
        t = QSystemTrayIcon(tepsi_simgesi(T.KAPALI), self); t.setToolTip("Olay Anı\ndinleyici kapalı"); m = QMenu()
        self.tepsi_ac = m.addAction("Olay Anı'nı aç", self.one_getir); self.tepsi_dinle = m.addAction("Dinlemeyi başlat", self.dinleme_degistir); m.addSeparator()
        self.tepsi_kapat = m.addAction("Tamamen kapat", self.tamamen_kapat); self._tepsi_menu = m
        t.setContextMenu(m); t.activated.connect(lambda r: self.one_getir() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None); t.show(); self.tepsi = t

    def _tepsi_yaz(self):
        if not self.tepsi or not self.depo.durum or self._kapaniyor: return
        d = self.depo.durum
        renk = {"calisiyor": T.CANLI, "aciliyor": T.BILGI, "hata": T.HATA_CERCEVE, "yanit_vermiyor": T.UYARI}.get(d.durum, T.KAPALI)
        if d.adres and d.adres.degisti and getattr(d.tunel, "saglayici", None) != "posta": renk = T.UYARI
        if renk != getattr(self, "_tepsi_renk", None): self._tepsi_renk = renk; self.tepsi.setIcon(tepsi_simgesi(renk))
        self.tepsi_dinle.setText("Dinlemeyi durdur" if d.calisiyor else "Dinlemeyi başlat")
        if d.durum == "calisiyor": metin = f"dinliyor · {sum(1 for a in self.depo.yayincilar if self.depo.canli_mi(a))} canlı"
        elif d.durum == "hata": metin = ((d.hata_mesaji or d.mesaj or "hata").strip().replace("\n", " "))[:90]
        else: metin = {"aciliyor": "açılıyor…", "yanit_vermiyor": "dinleyici yanıt vermiyor"}.get(d.durum, "dinleyici kapalı")
        ipucu = f"Olay Anı\n{metin}"
        if self.tepsi.toolTip() != ipucu: self.tepsi.setToolTip(ipucu)

    def one_getir(self, belirtec=None):
        self.show(); self.setWindowState(self.windowState() & ~Qt.WindowMinimized); self.raise_(); self.activateWindow()
        if belirtec:
            try: self.windowHandle().requestActivate()
            except Exception: pass

    def tepside_baslat(self):
        if self.tepsi: return True
        return False

    def _soketi_birak(self):
        sk = getattr(QApplication.instance(), "sunucu", None)
        if sk is not None:
            try: sk.close(); QLocalServer.removeServer(sk.serverName())
            except Exception: pass

    def hafife_gec(self):
        """Pencere kapandı: ağır arayüz bellekten ÇIKAR, yerine hafif tepsi süreci (arayuz/tepsi_hafif.py) geçer; dinleme sürer."""
        if self._kapaniyor: return
        self._kapaniyor = True
        self.depo.durdur_yoklama()
        if self.tepsi: self.tepsi.hide()
        self._soketi_birak()
        ilk = not QSettings("OlayAni", "arayuz").value("tepsi/balon_gosterildi", False, type=bool)
        _hafif_baslat(ilk)
        QTimer.singleShot(0, QApplication.quit)

    def closeEvent(self, e):
        if self._cikiyor or not self.tepsi or not self._arka_planda_mi() or QGuiApplication.instance().isSavingSession():
            self.depo.durdur_yoklama(); self._soketi_birak(); e.accept(); QApplication.quit(); return
        self.hafife_gec(); e.accept()                      # pencereyi Qt kendisi kapatır (closeEvent içinde elle hide() çağrılmaz)

    def tamamen_kapat(self):
        """Tepsi menüsü: arkadaki HER ŞEYİ (dinleyici, analiz, kesit motoru, tünel) durdurur, sonra uygulama çıkar. Alt süreçte, arayüz donmaz."""
        if self._kapaniyor: return
        self._kapaniyor = True; self.depo.durdur_yoklama()
        if self.tepsi:
            for a in (self.tepsi_ac, self.tepsi_dinle, self.tepsi_kapat): a.setEnabled(False)
            self.tepsi.setToolTip("Olay Anı\nKapatılıyor…")
        self.hide(); self._soketi_birak()
        def bitti(_kod):
            if self.tepsi: self.tepsi.hide()
            self._cikiyor = True; QApplication.quit()
        from .tepsi_hafif import kapat_islemi
        self._kapat_islemi = kapat_islemi(self, ilerleme=lambda m: self.tepsi and self.tepsi.setToolTip(f"Olay Anı\nKapatılıyor… {m}"), bitti=bitti)

    def cik(self):
        self._cikiyor = True; self.close()
