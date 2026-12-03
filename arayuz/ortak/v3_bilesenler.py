"""v3 ortak bileşenleri (docs/tasarim.md v3.0). Sahibi: frontend-1. frontend-2 yalnız KULLANIR; değişiklik isteği patrona.

KISA API
  PuanRozeti(puan, boyut=28, gerekce="")      yuvarlak 0-100. >=70 sarı dolgu, 50-69 sarı çerçeve, <50 gri çerçeve; puan=None -> "…" gri.
      .ayarla(puan, gerekce="")  .puan (int|None)  .renk_sinifi(puan) -> "yuksek"|"orta"|"dusuk"|"yok"   (tooltip = tam gerekçe)
  ZamanCubugu(sure, isaret_sn=None, tutamaclar=0)  8 px çubuk. tutamaclar=0: oynatma çubuğu (tıkla/sürükle -> saniye_degisti(float)).
      tutamaclar=2: aralık seçimi (aralik_degisti(bas, bit)). .sure_ata(sn) .konum_ata(sn) .isaret_ata(sn|None|[sn..])
      .aralik_ata(bas, bit) .aralik() -> (bas, bit) .min_aralik (varsayılan 5 sn). Klavye: <-/-> 1 sn, Shift 10 sn, Tab/Up/Down tutamak değiştirir.
  KuyrukSatiri(kucuk, baslik, durum, yuzde, alt_metin, eylemler)   64 px. kucuk: QPixmap | ikon adı | None.
      durum: "metin" ya da ("metin", ton)  ton: notr|sari|canli|bilgi|uyari|hata|gri.  yuzde: 0-100 | None (çubuk yok).
      eylemler: [(metin, geri_cagri, tur)]  tur: birincil|ikincil|hayalet|tehlike. .ayarla(...) aynı argümanlar. .dar_ata(bool): eylemler "⋯" menüsüne girer.
  SinirKutusu(baslik, maddeler, ikon="info", ton="bilgi", katlanir=True)  bilgi/uyarı kutusu, sol şerit, "Ayrıntı ▾" katlanır. .ac(bool)
  SahteVeriBandi(metin="Gerçek hesap bağlı değil; gördüklerin örnektir.")  32 px mavi ince bant + "Deneme verisi" rozeti.
  HesapYokKarti(baslik, metin, dugme=("Metin", geri_cagri), ikon="key-round")  BosDurum + birincil düğme. .dugme
Hiçbirinde ham hex yok; renkler tema.py'den."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from . import tema as T
from .bilesenler import Dugme
from .bilesenler2 import BosDurum, _TON
from .ikon import ikon as _ikon, piksel


# =============================================================== PuanRozeti
class PuanRozeti(QWidget):
    """Yuvarlak 0-100 puan. tasarim v3.0."""
    def __init__(self, puan=None, boyut=28, gerekce="", parent=None):
        super().__init__(parent); self._p = None; self._b = boyut; self.setFixedSize(boyut, boyut); self.ayarla(puan, gerekce)

    @staticmethod
    def renk_sinifi(puan):
        if puan is None: return "yok"
        return "yuksek" if puan >= 70 else ("orta" if puan >= 50 else "dusuk")

    @property
    def puan(self): return self._p

    def ayarla(self, puan, gerekce=""):
        try: self._p = None if puan is None else max(0, min(100, int(round(float(puan)))))
        except (TypeError, ValueError): self._p = None
        s = "Hesaplanıyor…" if self._p is None else f"Video değeri {self._p}/100"
        self.setToolTip(f"{s}\n{gerekce}" if gerekce else s); self.setAccessibleName(s); self.update()

    def sizeHint(self): return QSize(self._b, self._b)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); s = self.renk_sinifi(self._p)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2); w = max(1.5, self._b / 16)
        r = r.adjusted(w / 2, w / 2, -w / 2, -w / 2)
        if s == "yuksek": p.setPen(Qt.NoPen); p.setBrush(QColor(T.SARI)); yazi = T.YAZI_TERS
        elif s == "orta": p.setPen(QPen(QColor(T.SARI), w)); p.setBrush(Qt.NoBrush); yazi = T.SARI
        else: p.setPen(QPen(QColor(T.CIZGI_GUCLU), w)); p.setBrush(Qt.NoBrush); yazi = T.YAZI2
        p.drawEllipse(r)
        p.setPen(QColor(yazi)); px = max(10, int(self._b * (0.42 if self._b >= 40 else 0.4)))
        p.setFont(T.font(px, 700)); p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignCenter, "…" if self._p is None else str(self._p))


# =============================================================== ZamanCubugu
def _sn_metni(sn):
    sn = int(max(0, sn)); s, d, k = sn // 3600, (sn % 3600) // 60, sn % 60
    return f"{s}:{d:02d}:{k:02d}" if s else f"{d}:{k:02d}"


class ZamanCubugu(QWidget):
    """Oynatma çubuğu (tutamaclar=0) ya da iki tutamaçlı aralık seçici (tutamaclar=2)."""
    saniye_degisti = Signal(float)
    aralik_degisti = Signal(float, float)
    TUTAMAK = 20

    def __init__(self, sure=0, isaret_sn=None, tutamaclar=0, parent=None):
        super().__init__(parent)
        self._sure = max(0.0, float(sure or 0)); self._kon = 0.0; self._t = tutamaclar; self.min_aralik = 5.0
        self._isaret = self._liste(isaret_sn); self._bas = 0.0; self._bit = self._sure; self._aktif = 0; self._surukle = None
        self.setFixedHeight(28); self.setMinimumWidth(80); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.StrongFocus); self.setCursor(Qt.PointingHandCursor); self.setMouseTracking(False)
        self.setAccessibleName("Zaman çubuğu")

    @staticmethod
    def _liste(x):
        if x is None: return []
        return [float(i) for i in x] if isinstance(x, (list, tuple)) else [float(x)]

    # ---- veri
    def sure_ata(self, sn):
        self._sure = max(0.0, float(sn or 0)); self._bit = min(self._bit, self._sure) if self._t else self._sure
        self._kon = min(self._kon, self._sure); self.update()
    def konum_ata(self, sn): self._kon = max(0.0, min(float(sn or 0), self._sure)); self.update()
    def isaret_ata(self, sn): self._isaret = self._liste(sn); self.update()
    def aralik_ata(self, bas, bit):
        bas = max(0.0, min(float(bas), self._sure)); bit = max(bas, min(float(bit), self._sure)); self._bas, self._bit = bas, bit; self.update()
    def aralik(self): return (self._bas, self._bit)
    def sure(self): return self._sure

    # ---- geometri
    def _x0(self): return self.TUTAMAK / 2 if self._t else 4
    def _gen(self): return max(1.0, self.width() - 2 * self._x0())
    def _x(self, sn): return self._x0() + (sn / self._sure if self._sure else 0) * self._gen()
    def _sn(self, x): return max(0.0, min(self._sure, (x - self._x0()) / self._gen() * self._sure)) if self._sure else 0.0
    def sizeHint(self): return QSize(240, 28)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); cy = self.height() / 2; x0, x1 = self._x0(), self.width() - self._x0()
        p.setPen(Qt.NoPen); p.setBrush(QColor(T.CIZGI)); p.drawRoundedRect(QRectF(x0, cy - 4, x1 - x0, 8), 4, 4)
        if self._t:
            p.setBrush(QColor(T.MARKA_SOLUK)); p.drawRect(QRectF(self._x(self._bas), cy - 4, max(1, self._x(self._bit) - self._x(self._bas)), 8))
            p.setBrush(QColor(T.MARKA)); p.drawRect(QRectF(self._x(self._bas), cy - 4, max(1, self._x(self._bit) - self._x(self._bas)), 2))
        elif self._sure:
            p.setBrush(QColor(T.MARKA)); p.drawRoundedRect(QRectF(x0, cy - 4, max(0, self._x(self._kon) - x0), 8), 4, 4)
        for sn in self._isaret:                                   # sarı elmas işaret
            x = self._x(sn); p.setBrush(QColor(T.SARI)); p.setPen(QPen(QColor(T.YUKSELTILMIS), 1))
            p.drawPolygon(QPolygonF([QPointF(x, cy - 8), QPointF(x + 6, cy), QPointF(x, cy + 8), QPointF(x - 6, cy)]))
        if self._t:
            for i, sn in enumerate((self._bas, self._bit)):
                x = self._x(sn); sec = (i == self._aktif)
                p.setPen(QPen(QColor(T.SARI) if (sec and self.hasFocus()) else QColor(T.CIZGI_GUCLU), 2)); p.setBrush(QColor(T.YAZI))
                p.drawRoundedRect(QRectF(x - 6, cy - 10, 12, 20), 4, 4)
        elif self._sure:
            x = self._x(self._kon); p.setPen(QPen(QColor(T.YAZI), 2)) if self.hasFocus() else p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.YAZI)); p.drawEllipse(QPointF(x, cy), 6, 6)

    # ---- fare / klavye
    def _en_yakin(self, x):
        return 0 if abs(x - self._x(self._bas)) <= abs(x - self._x(self._bit)) and not (self._bas == self._bit and x > self._x(self._bas)) else 1
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self._sure: return
        self.setFocus(); x = e.position().x()
        if self._t: self._aktif = self._en_yakin(x); self._surukle = self._aktif; self._tasi(x)
        else: self._surukle = 2; self._tasi(x)
    def mouseMoveEvent(self, e):
        if self._surukle is not None: self._tasi(e.position().x())
    def mouseReleaseEvent(self, e): self._surukle = None
    def _tasi(self, x):
        sn = self._sn(x)
        if self._t: self._ayarla_tutamak(self._surukle, sn)
        else: self._kon = sn; self.update(); self.saniye_degisti.emit(sn)
    def _ayarla_tutamak(self, i, sn):
        if i == 0: self._bas = max(0.0, min(sn, self._bit - min(self.min_aralik, self._sure)))
        else: self._bit = min(self._sure, max(sn, self._bas + min(self.min_aralik, self._sure)))
        self.update(); self.aralik_degisti.emit(self._bas, self._bit)
    def keyPressEvent(self, e):
        adim = 10 if e.modifiers() & Qt.ShiftModifier else 1
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            d = -adim if e.key() == Qt.Key_Left else adim
            if self._t: self._ayarla_tutamak(self._aktif, (self._bas if self._aktif == 0 else self._bit) + d)
            else: self._kon = max(0.0, min(self._sure, self._kon + d)); self.update(); self.saniye_degisti.emit(self._kon)
        elif self._t and e.key() in (Qt.Key_Up, Qt.Key_Down): self._aktif = 1 - self._aktif; self.update()
        else: super().keyPressEvent(e)
    def focusNextPrevChild(self, ileri):
        if self._t and self.hasFocus() and ((ileri and self._aktif == 0) or (not ileri and self._aktif == 1)):
            self._aktif = 1 - self._aktif; self.update(); return True
        return super().focusNextPrevChild(ileri)
    def focusInEvent(self, e): super().focusInEvent(e); self.update()
    def focusOutEvent(self, e): super().focusOutEvent(e); self.update()


# =============================================================== KuyrukSatiri
class _IlerlemeCubugu(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent); self._y = 0; self.setFixedHeight(6); self._renk = T.MARKA
    def ata(self, y, renk=None): self._y = max(0, min(100, float(y or 0))); self._renk = renk or T.MARKA; self.update()
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); p.setBrush(QColor(T.YUKSELTILMIS)); p.drawRoundedRect(self.rect(), 3, 3)
        if self._y > 0: p.setBrush(QColor(self._renk)); p.drawRoundedRect(QRectF(0, 0, max(6, self.width() * self._y / 100), self.height()), 3, 3)


class KuyrukSatiri(QFrame):
    """Tek tanım: YouTube yükleme, geçmiş indirme, oto edit ilerlemesi. 64 px."""
    def __init__(self, kucuk=None, baslik="", durum="", yuzde=None, alt_metin="", eylemler=None, parent=None):
        super().__init__(parent); self.setObjectName("KuyrukSatiri"); self.setFixedHeight(64); self._dar = False; self._eylem_listesi = []
        self.setStyleSheet(f"QFrame#KuyrukSatiri{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        h = QHBoxLayout(self); h.setContentsMargins(12, 0, 12, 0); h.setSpacing(12)
        self.k = QLabel(); self.k.setFixedSize(64, 36); self.k.setAlignment(Qt.AlignCenter)
        self.k.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:6px;"); h.addWidget(self.k)
        m = QVBoxLayout(); m.setSpacing(2); m.setContentsMargins(0, 0, 0, 0); m.setAlignment(Qt.AlignVCenter)
        self.b = QLabel(); self.b.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};"); self.b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.b.setMinimumWidth(0)
        self.a = QLabel(); self.a.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};"); self.a.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.a.setMinimumWidth(0)
        self.c = _IlerlemeCubugu(); m.addWidget(self.b); m.addWidget(self.c); m.addWidget(self.a); h.addLayout(m, 1)
        self.d = QLabel(); self.d.setFixedHeight(24); h.addWidget(self.d, 0, Qt.AlignVCenter)
        self.e_alan = QHBoxLayout(); self.e_alan.setSpacing(8); h.addLayout(self.e_alan)
        self.daha = QPushButton(); self.daha.setIcon(_ikon("ellipsis", 18, T.YAZI)); self.daha.setFixedSize(36, 36)
        self.daha.setProperty("tur", "hayalet"); self.daha.setToolTip("Diğer işlemler"); self.daha.setAccessibleName("Diğer işlemler"); self.daha.clicked.connect(self._menu); h.addWidget(self.daha); self.daha.hide()
        self.ayarla(kucuk, baslik, durum, yuzde, alt_metin, eylemler)

    def ayarla(self, kucuk=None, baslik="", durum="", yuzde=None, alt_metin="", eylemler=None):
        if isinstance(kucuk, QPixmap) and not kucuk.isNull(): self.k.setPixmap(kucuk.scaled(64, 36, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else: self.k.setPixmap(piksel(kucuk if isinstance(kucuk, str) and kucuk else "image-off", 18, T.YAZI3))
        self._baslik = baslik; self._alt = alt_metin or ""; self.b.setToolTip(baslik)
        dm, ton = (durum if isinstance(durum, tuple) else (durum, "gri")); self._durum = (dm, ton)
        zm, cr, yz = _TON.get(ton, _TON["gri"]); self.d.setText(dm); self.d.setVisible(bool(dm) and not self._dar)
        self.d.setStyleSheet(f"background:{zm}; border:1px solid {cr}; border-radius:12px; color:{yz}; padding:0 10px; font-size:12px; font-weight:600;")
        self.c.setVisible(yuzde is not None); self.c.ata(yuzde or 0, T.HATA_CERCEVE if ton == "hata" else (T.CANLI if ton == "canli" else T.MARKA))
        self._eylem_listesi = list(eylemler or []); self._eylemleri_kur(); self._yaz()

    def _eylemleri_kur(self):
        while self.e_alan.count():
            w = self.e_alan.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        if self._dar:
            self.daha.setVisible(bool(self._eylem_listesi)); return
        self.daha.hide()
        for ad, cb, *tur in self._eylem_listesi:
            b = Dugme(ad, tur[0] if tur else "ikincil", None, 36); b.clicked.connect(lambda _=False, c=cb: c()); self.e_alan.addWidget(b)

    def _menu(self):
        m = QMenu(self)
        for ad, cb, *_ in self._eylem_listesi: m.addAction(ad, cb)
        m.exec(self.daha.mapToGlobal(self.daha.rect().bottomLeft()))

    def dar_ata(self, dar):
        if dar == self._dar: return
        self._dar = bool(dar); self.d.setVisible(bool(self._durum[0]) and not self._dar); self._eylemleri_kur(); self._yaz()

    def _yaz(self):
        fm = QFontMetrics(self.b.font()); w = max(40, self.b.width() or 300)
        self.b.setText(fm.elidedText(self._baslik, Qt.ElideRight, w))
        alt = self._alt
        if self._dar and self._durum[0]: alt = (self._durum[0] + (" · " + alt if alt else ""))
        self.a.setText(QFontMetrics(self.a.font()).elidedText(alt, Qt.ElideRight, w)); self.a.setToolTip(alt)

    def resizeEvent(self, e): super().resizeEvent(e); self._yaz()
    def showEvent(self, e): super().showEvent(e); self._yaz()


# =============================================================== SinirKutusu
class SinirKutusu(QFrame):
    """Bilgi (mavi) ya da uyarı (turuncu) kutusu: sol 3 px şerit; maddeler katlanır."""
    def __init__(self, baslik, maddeler=None, ikon="info", ton="bilgi", katlanir=True, parent=None):
        super().__init__(parent); self.setObjectName("SinirKutusu")
        ana, zemin = (T.UYARI, T.UYARI_SOLUK) if ton == "uyari" else (T.BILGI, T.BILGI_SOLUK); self._ana = ana
        cerceve = T.rgba(ana, .4)
        self.setStyleSheet(f"QFrame#SinirKutusu{{background:{zemin}; border:1px solid {cerceve}; border-left:3px solid {ana}; border-radius:{T.R_GIRIS}px;}}")
        v = QVBoxLayout(self); v.setContentsMargins(12, 10, 12, 10); v.setSpacing(6)
        ust = QHBoxLayout(); ust.setSpacing(8)
        ik = QLabel(); ik.setPixmap(piksel(ikon, 16, ana)); ik.setFixedSize(16, 16); ik.setStyleSheet("background:transparent; border:none;"); ust.addWidget(ik, 0, Qt.AlignTop)
        self.baslik = QLabel(baslik); self.baslik.setWordWrap(True); self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent; border:none;")
        self.baslik.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum); ust.addWidget(self.baslik, 1)
        self.dugme = None; self.govde = QWidget(); self.govde.setStyleSheet("background:transparent; border:none;"); gv = QVBoxLayout(self.govde); gv.setContentsMargins(24, 0, 0, 0); gv.setSpacing(4)
        for m in (maddeler or []):
            t = QLabel(m); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent; border:none;"); gv.addWidget(t)
        if katlanir and maddeler:
            self.dugme = QPushButton("Ayrıntı ▾"); self.dugme.setCursor(Qt.PointingHandCursor); self.dugme.setFocusPolicy(Qt.TabFocus); self.dugme.setCheckable(True)
            self.dugme.setStyleSheet(f"QPushButton{{border:none; background:transparent; color:{ana}; font-size:12px; font-weight:600; min-height:24px; padding:0 4px;}}"
                                     f"QPushButton:hover{{background:transparent; text-decoration:underline;}} QPushButton:focus{{border:2px solid {T.SARI};}}")
            self.dugme.toggled.connect(self.ac); ust.addWidget(self.dugme, 0, Qt.AlignTop); self.govde.hide()
        v.addLayout(ust); v.addWidget(self.govde)
        if not (katlanir and maddeler): self.govde.setVisible(bool(maddeler))

    def ac(self, acik=True):
        self.govde.setVisible(bool(acik))
        if self.dugme:
            self.dugme.blockSignals(True); self.dugme.setChecked(bool(acik)); self.dugme.setText("Ayrıntı ▴" if acik else "Ayrıntı ▾"); self.dugme.blockSignals(False)


# =============================================================== SahteVeriBandi / HesapYokKarti
class SahteVeriBandi(QFrame):
    """32 px mavi ince bant: taklit/örnek veri uyarısı (dolgu değil)."""
    def __init__(self, metin="Gerçek hesap bağlı değil; gördüklerin örnektir.", parent=None):
        super().__init__(parent); self.setObjectName("SahteVeriBandi"); self.setFixedHeight(32)
        self.setStyleSheet(f"QFrame#SahteVeriBandi{{background:{T.BILGI_SOLUK}; border:1px solid {T.rgba(T.BILGI, .3)}; border-radius:{T.R_GIRIS}px;}}")
        h = QHBoxLayout(self); h.setContentsMargins(10, 0, 12, 0); h.setSpacing(10)
        r = QLabel("DENEME VERİSİ"); r.setFixedHeight(20); r.setStyleSheet(f"background:{T.BILGI_SOLUK}; color:{T.BILGI}; border:none; border-radius:10px; padding:0 8px; font-size:11px; font-weight:700;"); h.addWidget(r)
        self.metin = QLabel(metin); self.metin.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent; border:none;")
        self.metin.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.metin.setMinimumWidth(0); self.metin.setToolTip(metin); h.addWidget(self.metin, 1)
        self.setAccessibleName("Deneme verisi: " + metin)


class HesapYokKarti(BosDurum):
    """BosDurum + birincil düğme. dugme=(metin, geri_cagri)."""
    def __init__(self, baslik, metin="", dugme=None, ikon="key-round", parent=None):
        super().__init__(ikon, baslik, metin, None, parent)
        self.dugme = None
        if dugme:
            self.dugme = Dugme(dugme[0], "birincil", None, 40); self.dugme.clicked.connect(lambda: dugme[1]()); self.layout().addSpacing(4)
            self.layout().addWidget(self.dugme, 0, Qt.AlignCenter)
