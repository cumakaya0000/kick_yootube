"""Üst katman: uyarı bandı / bellek bekçisi gibi uygulama içi bildirimler için YERLEŞİME GİRMEYEN yüzen kart.

- Ana pencerenin çocuğudur (ayrı pencere AÇMAZ: Wayland'da alt yüzey tuzağı yok; video QQuickWidget olduğundan üstte kalır).
- İçerik yerleşimini itmez: pencerenin sağ üstünde (üst çubuğun altında) yüzer; 200-250 ms kayarak + solarak gelir/gider.
- Kararlılık: bir uyarı göstermeden önce 5 sn kesintisiz sürmeli (gelip giden durum titremesin). Aynı uyarı 10 dk içinde
  tekrar animasyonla çıkmaz; doğrudan küçük çip olarak gelir. Geçici bilgi (yeşil "düzeldi") 6 sn sonra kendiliğinden gider.
- Önemli uyarılar tamamen kaybolmaz: "Küçült" ya da 20 sn sonra kendiliğinden üst çipe iner, çipe tıklayınca geri açılır.
"""
from __future__ import annotations

import os
import time

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, Qt, QTimer
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import tema as T


def _simdi() -> float:
    return time.monotonic()


class UstKatman(QWidget):
    GENISLIK = 560
    ANIM_MS = int(os.environ.get("OLAYANI_BANT_ANIM_MS", 220))                 # ortam değişkenleri yalnız testler içindir
    KARARLILIK_MS = int(os.environ.get("OLAYANI_BANT_KARARLILIK_MS", 5000))
    TEKRAR_SN = 600
    OTO_KUCULT_MS = 20000
    GECICI_MS = 6000

    def __init__(self, pencere):
        super().__init__(pencere)
        self.pencere = pencere
        self.setObjectName("UstKatman")
        self._durum = "gizli"                  # gizli | kart | cip
        self._icerik: list[QWidget] = []
        self._son: dict[str, float] = {}       # anahtar -> en son kart olarak gösterildiği an
        self._bastirilan: set[str] = set()     # geçici olup gösterilip gizlenen (içerik sürse de yeniden çıkmaz)
        self._aday = None
        self._gosterilen = ""
        self._anim = None
        self._bekci = None
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        self.kart = QFrame(); self.kart.setObjectName("UstKart")
        self.kart.setStyleSheet(f"QFrame#UstKart{{background:{T.YAN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:10px;}}")
        kv = QVBoxLayout(self.kart); kv.setContentsMargins(1, 1, 1, 1); kv.setSpacing(0)
        self.govde = QVBoxLayout(); self.govde.setContentsMargins(0, 0, 0, 0); self.govde.setSpacing(0); kv.addLayout(self.govde)
        self.kucult = QPushButton("Küçült  ▴"); self.kucult.setCursor(Qt.PointingHandCursor); self.kucult.setFixedHeight(28); self.kucult.setFocusPolicy(Qt.TabFocus)
        self.kucult.setAccessibleName("Uyarıyı küçült"); self.kucult.setToolTip("Uyarı üst çipe iner; çipe tıklayınca geri açılır.")
        self.kucult.setStyleSheet(f"QPushButton{{border:none; background:transparent; color:{T.YAZI2}; font-size:12px; min-height:0; padding:0 12px;}}"
                                  f"QPushButton:hover{{color:{T.YAZI}; background:{T.HOVER};}}")
        self.kucult.clicked.connect(lambda: self.git("cip")); kv.addWidget(self.kucult)
        v.addWidget(self.kart)
        self.cip = QPushButton(""); self.cip.setCursor(Qt.PointingHandCursor); self.cip.setFixedHeight(30); self.cip.setAccessibleName("Uyarıları aç")
        self.cip.setToolTip("Uyarıları aç")
        self.cip.setStyleSheet(f"QPushButton{{background:{T.HATA_BANT}; color:#FFFFFF; border:1px solid {T.HATA_CERCEVE}; border-radius:15px; padding:0 14px; font-size:12px; font-weight:600; min-height:0;}}"
                               f"QPushButton:hover{{background:{T.HATA_CERCEVE};}}")
        self.cip.clicked.connect(lambda: self.git("kart")); v.addWidget(self.cip, 0, Qt.AlignRight)
        self.kart.hide(); self.cip.hide(); self.hide()
        self._t_aday = QTimer(self); self._t_aday.setSingleShot(True); self._t_aday.timeout.connect(self._aday_bitti)
        self._t_kapat = QTimer(self); self._t_kapat.setSingleShot(True); self._t_kapat.timeout.connect(self._kapat_bitti)
        self._t_kucult = QTimer(self); self._t_kucult.setSingleShot(True); self._t_kucult.timeout.connect(lambda: self._durum == "kart" and self.git("cip"))
        self._t_gecici = QTimer(self); self._t_gecici.setSingleShot(True); self._t_gecici.timeout.connect(self._gecici_bitti)
        pencere.installEventFilter(self)

    # ------------------------------------------------------------ içerik
    def ekle(self, w: QWidget):
        """İçeriği karta alır. Widget kendi görünürlüğünü yönetir (show/hide); katman bunu izler."""
        gorunur = not w.isHidden()
        w.setParent(self.kart); self.govde.addWidget(w)
        w.setVisible(gorunur)
        w.installEventFilter(self); self._icerik.append(w)
        if hasattr(w, "degisti"):
            try: w.degisti.connect(self.yenile)
            except Exception: pass
        QTimer.singleShot(0, self.yenile)

    def _aktif(self):
        return [w for w in self._icerik if shiboken6.isValid(w) and w.isVisibleTo(self.kart)]

    @staticmethod
    def _tur_anahtari(s: str) -> str:
        p = s.split(":")
        if p[0] == "A": return "A:" + ":".join(p[2:])         # aşama değişse de aynı adres = aynı uyarı
        if p[0] in ("E", "B"): return ":".join(p[:2]) if p[0] == "E" else "B"
        return s

    def _anahtar(self, aktif) -> tuple[str, bool]:
        parcalar, hepsi_y = [], True
        for w in aktif:
            im = getattr(w, "_imza", None)
            if im:
                for x in im:
                    if isinstance(x, str):
                        parcalar.append(self._tur_anahtari(x)); hepsi_y = hepsi_y and x.startswith("Y:")
            else:
                parcalar.append(type(w).__name__); hepsi_y = False
        return "|".join(sorted(parcalar)), (hepsi_y and bool(parcalar))

    def _sayi(self, aktif) -> int:
        n = 0
        for w in aktif:
            n += w.satir_sayisi() if hasattr(w, "satir_sayisi") else 1
        return max(1, n)

    # ------------------------------------------------------------ durum makinesi
    def yenile(self, *_):
        if not shiboken6.isValid(self): return
        aktif = self._aktif()
        if not aktif:
            self._t_aday.stop(); self._aday = None
            if self._durum != "gizli":
                if not self._t_kapat.isActive(): self._t_kapat.start(self.KARARLILIK_MS)
            else: self._bastirilan.clear()
            return
        self._t_kapat.stop()
        anahtar, gecici = self._anahtar(aktif)
        if self._durum != "gizli":
            self._gosterilen = anahtar; self._cip_yaz(aktif); self._boyutla(); return
        if anahtar in self._bastirilan: return
        if self._aday != anahtar:
            self._aday = anahtar; self._t_aday.start(0 if gecici else self.KARARLILIK_MS)

    def _aday_bitti(self):
        aktif = self._aktif()
        if not aktif or self._durum != "gizli": return
        anahtar, gecici = self._anahtar(aktif)
        if anahtar != self._aday: return
        self._aday = None; self._gosterilen = anahtar; self._cip_yaz(aktif)
        onceki = self._son.get(anahtar); self._son[anahtar] = _simdi()
        if gecici:
            self.git("kart"); self._t_gecici.start(self.GECICI_MS)
        elif onceki is not None and _simdi() - onceki < self.TEKRAR_SN: self.git("cip")      # aynı uyarı 10 dk içinde: sessizce çip
        else:
            self.git("kart"); self._t_kucult.start(self.OTO_KUCULT_MS)

    def _gecici_bitti(self):
        self._bastirilan.add(self._gosterilen); self.git("gizli")

    def _kapat_bitti(self):
        if self._aktif(): return
        self._bastirilan.clear(); self.git("gizli")

    def _cip_yaz(self, aktif=None):
        n = self._sayi(aktif if aktif is not None else self._aktif())
        self.cip.setText("⚠ " + ("1 uyarı" if n == 1 else f"{n} uyarı") + "  ▾")

    def git(self, durum: str):
        if not shiboken6.isValid(self) or durum == self._durum: return
        onceki = self._durum; self._durum = durum
        self._t_kucult.stop()
        if durum == "kart" and onceki != "kart": self._t_kucult.start(self.OTO_KUCULT_MS)
        if durum == "gizli":
            self._anim_calistir(False, self._gizle_bitti)
        elif onceki == "gizli":
            self._yerlestir(); self.show(); self.raise_(); self._anim_calistir(True)
        else:
            self._anim_calistir(False, lambda: (self._yerlestir(), self._anim_calistir(True)) if self._durum != "gizli" else None)

    def _yerlestir(self):
        self.kart.setVisible(self._durum == "kart"); self.cip.setVisible(self._durum == "cip"); self._boyutla()

    def _gizle_bitti(self):
        if self._durum == "gizli":
            self.hide(); self.kart.hide(); self.cip.hide()

    # ------------------------------------------------------------ konum / boyut
    def _boyutla(self):
        if self._durum == "gizli" or not shiboken6.isValid(self): return
        p = self.pencere; W, H = p.width(), p.height()
        y = T.UST_YUKSEKLIK + 8
        if self._durum == "cip":
            self._cip_yaz(); w = self.cip.sizeHint().width() + 8; h = self.cip.height()
        else:
            w = min(self.GENISLIK, max(260, W - 32))
            self.setFixedWidth(w); lay = self.layout(); lay.activate()
            h = lay.sizeHint().height()
            if lay.hasHeightForWidth(): h = max(h, lay.heightForWidth(w))
            h = min(h, max(60, H - y - 16))
        self.setFixedSize(w, h)
        if self._anim is None: self.move(max(8, W - w - 16), y)

    def hedef_konum(self) -> QPoint:
        return QPoint(max(8, self.pencere.width() - self.width() - 16), T.UST_YUKSEKLIK + 8)

    def eventFilter(self, o, e):
        t = e.type()
        if o is self.pencere:
            if t in (QEvent.Resize, QEvent.Show) and self._durum != "gizli": self._boyutla()
        elif t in (QEvent.Show, QEvent.Hide, QEvent.ShowToParent, QEvent.HideToParent): QTimer.singleShot(0, self.yenile)
        elif t == QEvent.LayoutRequest and self._durum == "kart": QTimer.singleShot(0, self._boyutla)
        return False

    # ------------------------------------------------------------ animasyon
    def _anim_calistir(self, girer: bool, bitis=None):
        if self._anim is not None:
            try: self._anim.stop()
            except Exception: pass
            self._anim = None
        self.setGraphicsEffect(None)
        if self.ANIM_MS <= 0:
            self._boyutla()
            if bitis: bitis()
            return
        self._boyutla()
        hedef = self.hedef_konum(); kayik = hedef + QPoint(36, 0)
        ef = QGraphicsOpacityEffect(self); self.setGraphicsEffect(ef)
        g = QParallelAnimationGroup(self)
        o = QPropertyAnimation(ef, b"opacity", g); o.setDuration(self.ANIM_MS); o.setStartValue(0.0 if girer else 1.0); o.setEndValue(1.0 if girer else 0.0)
        pz = QPropertyAnimation(self, b"pos", g); pz.setDuration(self.ANIM_MS); pz.setEasingCurve(QEasingCurve.OutCubic)
        pz.setStartValue(kayik if girer else hedef); pz.setEndValue(hedef if girer else kayik)
        self.move(kayik if girer else hedef); g.addAnimation(o); g.addAnimation(pz)
        self._anim = g

        def bitti():
            if self._anim is not g: return
            self._anim = None
            if shiboken6.isValid(self):
                self.setGraphicsEffect(None); self.move(self.hedef_konum()) if self._durum != "gizli" else None
                if bitis: bitis()
        g.finished.connect(bitti); g.start()
