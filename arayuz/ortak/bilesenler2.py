"""Frontend-2 ortak bileşenleri (docs/tasarim.md §3, §6, §7, §9).

Genel: BosDurum, Iskelet(+Liste), HataPaneli, KopyalaAlani, Onay (+DiyalogTaban, SebepDiyalogu), Anahtar, Cip,
KisaEtiket, AyarBolumu, AyarSatiri, DosyaDurumu (kontrol listesi). Olay bileşenleri: OlayTablosu, OlayKarti,
FiltreCubugu (aşağıda, ayrı bölüm). Renk/ölçü yalnız tema.py'den okunur.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtCore import (QEasingCurve, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QBoxLayout, QApplication, QDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.ikon import ikon, piksel

# --------------------------------------------------------------------------- Dugme (F1'inki varsa o)
try:                                    # pragma: no cover - F1 bileşeni hazırsa onu kullan
    from arayuz.ortak.bilesenler import Dugme
except Exception:                       # noqa
    class Dugme(QPushButton):           # F1 dosyası yokken kullanılan, aynı imzalı yedek
        def __init__(self, metin="", tur="ikincil", ikon=None, boyut=40, parent=None):
            super().__init__(metin, parent)
            self.setProperty("tur", tur)
            self.setProperty("boyut", str(boyut))
            self.setCursor(Qt.PointingHandCursor)
            self._ikon_ad = ikon
            self._tur = tur
            self._yukleniyor = False
            self._metin = metin
            self._ikon_ayarla(ikon)
            if not metin:
                self.setProperty("ikonlu", "true")
                self.setFixedSize(boyut if boyut <= 36 else 36, boyut if boyut <= 36 else 36)
            else:
                self.setMinimumWidth(self.sizeHint().width() + 4)

        def _ikon_ayarla(self, ad):
            if not ad:
                return
            renk = "#FFFFFF" if self._tur == "birincil" else (T.HATA_CERCEVE if self._tur == "tehlike" else T.YAZI)
            self.setIcon(ikon(ad, 16, renk))
            self.setIconSize(QSize(16, 16))

        def yukleniyor(self, b=True):
            self._yukleniyor = b
            self.setEnabled(not b)
            self.setText((self._metin + "…") if b and self._metin else self._metin)


def dugme_kilitle(d: QPushButton):
    """Düğme asla metninden küçülmesin (kesilme kuralı §2.5-1)."""
    d.setMinimumWidth(max(d.minimumWidth(), d.sizeHint().width() + 2))
    d.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return d


def ikon_dugme(ad, ipucu, tur="hayalet", boyut=36, renk=None):
    """Sadece ikonlu 36x36 düğme (+ tooltip + accessibleName)."""
    d = QPushButton()
    d.setProperty("tur", tur)
    d.setProperty("ikonlu", "true")
    d.setFixedSize(boyut, boyut)
    d.setCursor(Qt.PointingHandCursor)
    d.setIcon(ikon(ad, 18, renk or (T.HATA_CERCEVE if tur == "tehlike" else T.YAZI2)))
    d.setIconSize(QSize(18, 18))
    d.setToolTip(ipucu)
    d.setAccessibleName(ipucu)
    return d


def odak_halkasi_qss(sinif="QPushButton"):
    return f"{sinif}:focus {{ border:2px solid {T.SARI}; }}"


# --------------------------------------------------------------------------- yardımcılar
_EMOTE = re.compile(r"\[emote:\d+:([^\]]+)\]")


def metin_temiz(ham: str) -> str:
    """'[emote:4148074:HYPERCLAP]' -> 'HYPERCLAP'; art arda aynı emote: 'HYPERCLAP (3)'."""
    ham = ham or ""
    adlar = _EMOTE.findall(ham)
    if adlar and not _EMOTE.sub("", ham).strip():
        sayac = []
        for a in adlar:
            if sayac and sayac[-1][0] == a:
                sayac[-1][1] += 1
            else:
                sayac.append([a, 1])
        return " ".join(a if n == 1 else f"{a} (×{n})" for a, n in sayac)
    return _EMOTE.sub(lambda m: m.group(1), ham).strip()


_EMOTE_PARCA = re.compile(r"(\[emote:\d+:[^\]]+\]|:[A-Za-z][A-Za-z0-9_]*:)")


def emote_parcala(metin: str):
    """'merhaba :KEKW: x' / '[emote:1:KEKW]' -> [('metin','merhaba '), ('emote','KEKW'), ('metin',' x')]"""
    out = []
    for p in _EMOTE_PARCA.split(metin or ""):
        if not p:
            continue
        if p.startswith("[emote:"):
            out.append(("emote", p.rstrip("]").split(":", 2)[2]))
        elif p.startswith(":") and p.endswith(":") and len(p) > 2 and _EMOTE_PARCA.fullmatch(p):
            out.append(("emote", p[1:-1]))
        else:
            out.append(("metin", p))
    return out


class EmoteliSatir(QWidget):
    """Tek satır metin; emote adları 'hap' (pill) olarak (tasarım §5.1.1). Sığmayan kısım kırpılır."""

    def __init__(self, metin="", yazi_px=14, renk=None, kalin=True, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(0)
        for tur, t in emote_parcala(metin):
            l = QLabel(t)
            if tur == "emote":
                l.setStyleSheet(f"background:rgba(255,255,255,26); border-radius:10px; padding:1px 8px; font-size:{max(11, yazi_px - 2)}px; "
                                f"font-weight:600; color:{T.YAZI};")
                l.setFixedHeight(20)
            else:
                l.setStyleSheet(f"background:transparent; font-size:{yazi_px}px; font-weight:{600 if kalin else 400}; color:{renk or T.YAZI};")
            h.addWidget(l)
        h.addStretch(1)
        self.setToolTip(metin)


_AVATAR_RENK = ["#E8264F", "#FF9F43", "#4DA3FF", "#B15CFF", "#2EC4B6", "#F7B801", "#6C8CFF", "#FF6B8A"]


def avatar_rengi(ad: str) -> QColor:
    return QColor(_AVATAR_RENK[sum(ord(c) for c in (ad or "?")) % len(_AVATAR_RENK)])


def avatar_pixmap(ad: str, boyut=28) -> QPixmap:
    dpr = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    pm = QPixmap(int(boyut * dpr), int(boyut * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = avatar_rengi(ad)
    p.setBrush(QColor(c.red(), c.green(), c.blue(), 60))
    p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), 150), 1))
    p.drawEllipse(QRectF(0.5, 0.5, boyut - 1, boyut - 1))
    p.setPen(c.lighter(130))
    f = T.font(max(10, int(boyut * 0.46)), 700)
    p.setFont(f)
    p.drawText(QRectF(0, 0, boyut, boyut), Qt.AlignCenter, B.bas_harf(B.gosterim_adi(ad)))
    p.end()
    return pm


class KisaEtiket(QLabel):
    """Tek satır, sığmazsa sonu '…' (ya da ortası) ve tam metin tooltip'te. Yatayda küçülebilir."""

    def __init__(self, metin="", orta=False, parent=None):
        super().__init__(parent)
        self._tam = ""
        self._orta = orta
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(0)
        self.setTam(metin)

    def setTam(self, metin: str):
        self._tam = metin or ""
        self._guncelle()

    def tam(self):
        return self._tam

    def _guncelle(self):
        fm = QFontMetrics(self.font())
        kip = Qt.ElideMiddle if self._orta else Qt.ElideRight
        w = max(self.width(), 10)
        kisa = fm.elidedText(self._tam, kip, w)
        super().setText(kisa)
        self.setToolTip(self._tam if kisa != self._tam else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._guncelle()

    def sizeHint(self):
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self._tam) + 2, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())


def etiket(metin="", tip="govde", renk=None, kelime=False, parent=None) -> QLabel:
    l = QLabel(metin, parent)
    l.setStyleSheet(f"{T.tip_qss(tip)} color:{renk or T.YAZI}; background:transparent;")
    l.setWordWrap(kelime)
    return l


def ayirac(dikey=False) -> QFrame:
    f = QFrame()
    f.setObjectName("Ayirac")
    if dikey:
        f.setFixedWidth(1)
    else:
        f.setFixedHeight(1)
    return f


def temizle(layout):
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w:
            w.setParent(None)
            w.deleteLater()
        elif it.layout():
            temizle(it.layout())


def kart_cercevesi(parent=None, ic=16) -> QFrame:
    f = QFrame(parent)
    f.setObjectName("Kart")
    return f


# --------------------------------------------------------------------------- Cip
_TON = {
    "notr": (T.YUKSELTILMIS, T.CIZGI, T.YAZI),
    "sari": (T.SARI_SOLUK, "transparent", T.SARI),
    "canli": (T.CANLI_SOLUK, "transparent", T.CANLI),
    "bilgi": (T.BILGI_SOLUK, "transparent", T.BILGI),
    "uyari": (T.UYARI_SOLUK, T.UYARI_CERCEVE, T.UYARI),
    "hata": (T.HATA_ZEMIN, T.HATA_CERCEVE, T.HATA_YAZI),
    "marka": (T.MARKA_SOLUK, "transparent", T.MARKA_YAZI),
    "gri": (T.YUKSELTILMIS, "transparent", T.YAZI2),
}


class Cip(QFrame):
    """Küçük rozet/çip: [ikon] metin. ton: notr|sari|canli|bilgi|uyari|hata|marka|gri."""
    tiklandi = Signal()

    def __init__(self, metin="", ton="notr", ikon_ad=None, mono=False, kapat=False, tiklanabilir=False, parent=None):
        super().__init__(parent)
        self.setObjectName("CipF2")
        zemin, cerceve, yazi = _TON.get(ton, _TON["notr"])
        self._tik = tiklanabilir or kapat
        self.setStyleSheet(
            f"QFrame#CipF2 {{ background:{zemin}; border:1px solid {cerceve}; border-radius:12px; }}"
            + (f"QFrame#CipF2:hover {{ background:{T.HOVER}; }}" if self._tik else ""))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(6)
        self.setFixedHeight(24)
        if ikon_ad:
            ik = QLabel()
            ik.setPixmap(piksel(ikon_ad, 14, yazi))
            ik.setFixedSize(14, 14)
            lay.addWidget(ik)
        self.yazi = QLabel(metin)
        self.yazi.setStyleSheet(f"{T.tip_qss('mono' if mono else 'kucuk')} font-size:12px; font-weight:600; color:{yazi}; "
                                f"background:transparent; border:none;")
        lay.addWidget(self.yazi)
        if kapat:
            x = QLabel()
            x.setPixmap(piksel("x", 12, yazi))
            x.setFixedSize(12, 12)
            lay.addWidget(x)
        if self._tik:
            self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def mouseReleaseEvent(self, e):
        if self._tik and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.tiklandi.emit()
        super().mouseReleaseEvent(e)


# --------------------------------------------------------------------------- BosDurum
class BosDurum(QWidget):
    """Ortada 48 px soluk ikon + başlık + tek cümle + en çok bir düğme (§3)."""

    def __init__(self, ikon_ad, baslik, aciklama="", dugme=None, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignCenter)
        ik = QLabel()
        ik.setPixmap(piksel(ikon_ad, 48, T.YAZI3))
        ik.setAlignment(Qt.AlignCenter)
        ik.setFixedSize(56, 56)
        lay.addWidget(ik, 0, Qt.AlignCenter)
        b = QLabel(baslik)
        b.setAlignment(Qt.AlignCenter)
        b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI};")
        b.setWordWrap(False)
        tek = b.sizeHint().width()
        b.setWordWrap(True)
        b.setMinimumWidth(min(tek + 6, 460))        # başlık gereksiz yere ikiye bölünüp alttan kırpılmasın
        lay.addWidget(b, 0, Qt.AlignCenter)
        self.aciklama = QLabel(aciklama)
        self.aciklama.setAlignment(Qt.AlignCenter)
        self.aciklama.setWordWrap(True)
        self.aciklama.setMaximumWidth(460)
        self.aciklama.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")
        self.aciklama.setVisible(bool(aciklama))
        lay.addWidget(self.aciklama, 0, Qt.AlignCenter)
        self.dugme = None
        if dugme:
            metin, cb = dugme
            self.dugme = Dugme(metin, "ikincil", None, 40)
            self.dugme.clicked.connect(lambda: cb())
            lay.addSpacing(4)
            lay.addWidget(self.dugme, 0, Qt.AlignCenter)


# --------------------------------------------------------------------------- Iskelet
class Iskelet(QFrame):
    """hover zeminli kutu, 1,4 sn nabız."""

    def __init__(self, en=None, boy=16, parent=None):
        super().__init__(parent)
        if en:
            self.setFixedWidth(en)
        self.setFixedHeight(boy)
        self._a = QVariantAnimation(self)
        self._a.setDuration(1400)
        self._a.setStartValue(0.55)
        self._a.setKeyValueAt(0.5, 1.0)
        self._a.setEndValue(0.55)
        self._a.setLoopCount(-1)
        self._a.valueChanged.connect(self._ciz)
        self._ciz(0.8)

    def _ciz(self, v):
        c = QColor(T.HOVER)
        c.setAlphaF(float(v))
        self.setStyleSheet(f"background:rgba({c.red()},{c.green()},{c.blue()},{int(float(v)*255)}); "
                           f"border-radius:{T.R_KUCUK}px;")

    def showEvent(self, e):
        self._a.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._a.stop()
        super().hideEvent(e)


class IskeletListe(QWidget):
    """n satırlık iskelet; 10 sn'den uzun sürerse 'Biraz uzun sürüyor… [Tekrar dene]' çıkar."""
    tekrar = Signal()

    def __init__(self, satir=6, boy=44, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        for _ in range(satir):
            s = Iskelet(None, boy)
            s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            lay.addWidget(s)
        self.uzun = QWidget()
        ul = QHBoxLayout(self.uzun)
        ul.setContentsMargins(0, 8, 0, 0)
        ul.addStretch()
        ul.addWidget(etiket("Biraz uzun sürüyor…", "govde", T.YAZI2))
        d = Dugme("Tekrar dene", "ikincil", "refresh-cw", 36)
        d.clicked.connect(self.tekrar.emit)
        ul.addWidget(d)
        ul.addStretch()
        self.uzun.hide()
        lay.addWidget(self.uzun)
        lay.addStretch()
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(10_000)
        self._t.timeout.connect(self.uzun.show)

    def showEvent(self, e):
        self.uzun.hide()
        self._t.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._t.stop()
        super().hideEvent(e)


# --------------------------------------------------------------------------- HataPaneli
class HataPaneli(QFrame):
    """Bordo zemin + çerçeve + x-circle; başlık, tek cümle, eylemler, açılır ayrıntı."""

    def __init__(self, baslik, metin="", eylemler=None, ayrinti=None, parent=None):
        super().__init__(parent)
        self.setObjectName("HataPaneliF2")
        self.setStyleSheet(f"QFrame#HataPaneliF2 {{ background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; "
                           f"border-radius:{T.R_KART}px; }}")
        kok = QVBoxLayout(self)
        kok.setContentsMargins(16, 14, 16, 14)
        kok.setSpacing(8)
        ust = QHBoxLayout()
        ust.setSpacing(12)
        ik = QLabel()
        ik.setPixmap(piksel("x-circle", 20, T.HATA_CERCEVE))
        ik.setFixedSize(20, 20)
        ust.addWidget(ik, 0, Qt.AlignTop)
        kol = QVBoxLayout()
        kol.setSpacing(2)
        b = QLabel(baslik)
        b.setStyleSheet(f"{T.tip_qss('govde_k')} color:#fff; background:transparent;")
        b.setWordWrap(True)
        kol.addWidget(b)
        if metin:
            m = QLabel(metin)
            m.setWordWrap(True)
            m.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_YAZI}; background:transparent;")
            kol.addWidget(m)
        ust.addLayout(kol, 1)
        kok.addLayout(ust)
        alt = QHBoxLayout()
        alt.setSpacing(8)
        alt.addSpacing(32)
        for metin_, cb in (eylemler or []):
            d = Dugme(metin_, "ikincil", None, 36)
            d.clicked.connect(lambda _=False, c=cb: c())
            alt.addWidget(dugme_kilitle(d))
        self._ayr = None
        if ayrinti:
            self._ayr_d = Dugme("Ayrıntı", "hayalet", "chevron-down", 36)
            self._ayr_d.clicked.connect(self._ayr_ac)
            alt.addWidget(dugme_kilitle(self._ayr_d))
            self._ayr = QPlainTextEdit(ayrinti)
            self._ayr.setReadOnly(True)
            self._ayr.setFixedHeight(120)
            self._ayr.setStyleSheet(f"{T.tip_qss('mono')} background:{T.ZEMIN}; color:{T.HATA_YAZI}; border:1px solid {T.CIZGI};")
            self._ayr.hide()
        alt.addStretch()
        kok.addLayout(alt)
        if self._ayr:
            kok.addWidget(self._ayr)

    def _ayr_ac(self):
        self._ayr.setVisible(not self._ayr.isVisible())


# --------------------------------------------------------------------------- KopyalaAlani
def panoya(metin: str):
    QGuiApplication.clipboard().setText(metin)


class KopyalaAlani(QFrame):
    """Salt okunur mono kutu (ortası '…') + [Kopyala]; basınca 2 sn 'Kopyalandı ✓'."""
    kopyalandi = Signal(str)

    def __init__(self, metin="", panoya_metni=None, parent=None):
        super().__init__(parent)
        self.setObjectName("Kutu")
        self.setStyleSheet(f"QFrame#Kutu {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; "
                           f"border-radius:{T.R_GIRIS}px; }}")
        self._pano = panoya_metni
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 4, 4)
        lay.setSpacing(8)
        self.etiket = KisaEtiket(metin, orta=True)
        self.etiket.setFont(T.tip("mono"))
        self.etiket.setStyleSheet(f"color:{T.YAZI}; background:transparent; border:none;")
        lay.addWidget(self.etiket, 1)
        self.dugme = Dugme("Kopyala", "ikincil", "copy", 36)
        self.dugme.setMinimumWidth(self.dugme.sizeHint().width() + 30)   # 'Kopyalandı ✓' sığsın
        self.dugme.clicked.connect(self.kopyala)
        lay.addWidget(self.dugme)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(2000)
        self._t.timeout.connect(lambda: self.dugme.setText("Kopyala"))
        self.setFixedHeight(46)

    def setMetin(self, metin, panoya_metni=None):
        self.etiket.setTam(metin or "")
        self._pano = panoya_metni

    def metin(self):
        return self._pano if self._pano is not None else self.etiket.tam()

    def kopyala(self):
        panoya(self.metin())
        self.dugme.setText("Kopyalandı ✓")
        self._t.start()
        self.kopyalandi.emit(self.metin())


# --------------------------------------------------------------------------- Diyalog tabanı + Onay
class _Perde(QWidget):
    def __init__(self, ana: QWidget):
        super().__init__(ana)
        self._ana = ana
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setGeometry(ana.rect())
        ana.installEventFilter(self)

    def eventFilter(self, o, e):
        if o is self._ana and e.type() == e.Type.Resize:
            self.setGeometry(self._ana.rect())
        return False

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 160))


class DiyalogTaban(QDialog):
    """Çerçevesiz, yukseltilmis, r_diyalog, gölge, perde arkası. `govde` = içerik QVBoxLayout'u."""

    def __init__(self, parent=None, genislik=440, baslik=None):
        ana = parent.window() if parent is not None else None
        super().__init__(ana)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        dis = QVBoxLayout(self)
        dis.setContentsMargins(32, 32, 32, 32)
        self.kutu = QFrame()
        self.kutu.setObjectName("DiyalogKutu")
        self.kutu.setStyleSheet(f"QFrame#DiyalogKutu {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; "
                                f"border-radius:{T.R_DIYALOG}px; }}")
        g = QGraphicsDropShadowEffect(self.kutu)
        g.setBlurRadius(48)
        g.setOffset(0, 16)
        g.setColor(QColor(0, 0, 0, 153))
        self.kutu.setGraphicsEffect(g)
        self.kutu.setFixedWidth(genislik)
        dis.addWidget(self.kutu)
        self.govde = QVBoxLayout(self.kutu)
        self.govde.setContentsMargins(24, 24, 24, 24)
        self.govde.setSpacing(12)
        if baslik:
            b = QLabel(baslik)
            b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
            b.setWordWrap(True)
            self.govde.addWidget(b)
        self._perde = None

    def exec(self):
        ana = self.parentWidget()
        if ana is not None:
            self._perde = _Perde(ana)
            self._perde.show()
            self._perde.raise_()
        self.adjustSize()
        if ana is not None:
            g = ana.frameGeometry()
            self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)
        try:
            return super().exec()
        finally:
            if self._perde is not None:
                self._perde.hide()
                self._perde.deleteLater()
                self._perde = None

    def butonlar(self, sol, sag, tehlikeli=False, sag_tur=None):
        """Alt düğme satırı: sol=vazgeç, sag=işlem. Dönüş: (sol_dugme, sag_dugme)."""
        satir = QHBoxLayout()
        satir.setSpacing(8)
        satir.addStretch()
        d1 = dugme_kilitle(Dugme(sol, "ikincil", None, 40))
        d2 = dugme_kilitle(Dugme(sag, sag_tur or ("tehlike" if tehlikeli else "birincil"), None, 40))
        satir.addWidget(d1)
        satir.addWidget(d2)
        self.govde.addSpacing(4)
        self.govde.addLayout(satir)
        d1.clicked.connect(self.reject)
        d2.clicked.connect(self.accept)
        d2.setDefault(True)
        d2.setFocus()
        return d1, d2


class Onay(DiyalogTaban):
    """Onay(baslik, metin, sol, sag, tehlikeli) — 440 px. `Onay.sor(...)` True = sağ düğme."""

    def __init__(self, parent, baslik, metin, sol="Vazgeç", sag="Tamam", tehlikeli=False):
        super().__init__(parent, 440, baslik)
        m = QLabel(metin)
        m.setWordWrap(True)
        m.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        self.govde.addWidget(m)
        self.butonlar(sol, sag, tehlikeli)

    @staticmethod
    def sor(parent, baslik, metin, sol="Vazgeç", sag="Tamam", tehlikeli=False) -> bool:
        return Onay(parent, baslik, metin, sol, sag, tehlikeli).exec() == QDialog.DialogCode.Accepted


VARSAYILAN_SEBEPLER = ["Yayına giriş/selamlaşma", "Raid", "Abone yağmuru", "Çekiliş/komut", "Bot/spam", "Emote spamı"]


class SebepDiyalogu(DiyalogTaban):
    """'#006 neden sahte?' — sık kullanılan çipler + başka sebep kutusu (§6.4)."""

    def __init__(self, parent, no_metni, sebepler):
        super().__init__(parent, 440, f"{no_metni} neden sahte?")
        self.sebep = ""
        alt = etiket("Sık kullanılanlar", "mikro", T.YAZI3)
        self.govde.addWidget(alt)
        kap = QWidget()
        ak = AkisDuzeni(kap, 8, 8)
        for s in (sebepler or VARSAYILAN_SEBEPLER)[:10]:
            c = Cip(B.kisalt(s, 24), "notr", tiklanabilir=True)
            c.setToolTip(s)
            c.tiklandi.connect(lambda s=s: self._sec(s))
            ak.addWidget(c)
        self.govde.addWidget(kap)
        self.govde.addWidget(etiket("Başka sebep", "mikro", T.YAZI3))
        self.kutu_giris = QLineEdit()
        self.kutu_giris.setPlaceholderText("Kısaca yaz (isteğe bağlı)")
        self.kutu_giris.textChanged.connect(self._yazildi)
        self.kutu_giris.returnPressed.connect(self.accept)
        self.govde.addWidget(self.kutu_giris)
        self._d1, self._d2 = self.butonlar("Vazgeç", "Sebepsiz Kaydet", tehlikeli=False)
        self._d2.setMinimumWidth(self._d2.sizeHint().width() + 40)
        self.kutu_giris.setFocus()

    def _sec(self, s):
        self.kutu_giris.setText(s)
        self.accept()

    def _yazildi(self, t):
        self._d2.setText("Sahte Olarak Kaydet" if t.strip() else "Sebepsiz Kaydet")

    def sebep_metni(self):
        return self.kutu_giris.text().strip()

    @staticmethod
    def sor(parent, no_metni, sebepler):
        d = SebepDiyalogu(parent, no_metni, sebepler)
        return d.sebep_metni() if d.exec() == QDialog.DialogCode.Accepted else None


# --------------------------------------------------------------------------- Akış düzeni (sarmalayan)
from PySide6.QtWidgets import QLayout, QLayoutItem  # noqa: E402


class AkisDuzeni(QLayout):
    """Çipler satıra sığmayınca alt satıra saran düzen."""

    def __init__(self, parent=None, aralik_x=8, aralik_y=8):
        super().__init__(parent)
        self._oge: list[QLayoutItem] = []
        self._x, self._y = aralik_x, aralik_y
        self.setContentsMargins(0, 0, 0, 3)

    def addItem(self, it):
        self._oge.append(it)

    def count(self):
        return len(self._oge)

    def itemAt(self, i):
        return self._oge[i] if 0 <= i < len(self._oge) else None

    def takeAt(self, i):
        return self._oge.pop(i) if 0 <= i < len(self._oge) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._yerlestir(QRect(0, 0, w, 0), False)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._yerlestir(r, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._oge:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _yerlestir(self, r, gercek):
        m = self.contentsMargins()
        x0, y0 = r.x() + m.left(), r.y() + m.top()
        sag = r.right() - m.right()
        satirlar, mevcut, x = [], [], x0
        for it in self._oge:
            if it.widget() is not None and it.widget().isHidden():
                continue
            sz = it.sizeHint()
            if (x + sz.width() > sag or it.widget().property("satirBasi")) and mevcut:
                satirlar.append(mevcut)
                mevcut, x = [], x0
            mevcut.append((it, sz))
            x += sz.width() + self._x
        if mevcut:
            satirlar.append(mevcut)
        y = y0
        for sat in satirlar:
            h = max(sz.height() for _, sz in sat)
            x = x0
            for it, sz in sat:
                if gercek:
                    it.setGeometry(QRect(QPoint(x, y + (h - sz.height()) // 2), sz))
                x += sz.width() + self._x
            y += h + self._y
        return (y - self._y if satirlar else y0) - r.y() + m.bottom()


# --------------------------------------------------------------------------- Anahtar (toggle)
class Anahtar(QAbstractButton):
    """40x22 aç/kapa anahtarı; 180 ms kayar, klavyeyle (Boşluk) çalışır, odakta sarı halka."""

    def __init__(self, acik=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(acik)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._v = 1.0 if acik else 0.0
        self._a = QVariantAnimation(self)
        self._a.setDuration(T.HAREKET_NORMAL)
        self._a.setEasingCurve(QEasingCurve.OutCubic)
        self._a.valueChanged.connect(self._yaz)
        self.toggled.connect(self._git)
        self.setAccessibleName("Anahtar")

    def _yaz(self, v):
        self._v = float(v)
        self.update()

    def _git(self, acik):
        self._a.stop()
        self._a.setStartValue(self._v)
        self._a.setEndValue(1.0 if acik else 0.0)
        self._a.start()

    def sizeHint(self):
        return QSize(44, 26)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 2, 42, 22)
        k = QColor(T.CIZGI_GUCLU)
        a = QColor(T.MARKA_DUGME)
        c = QColor(int(k.red() + (a.red() - k.red()) * self._v), int(k.green() + (a.green() - k.green()) * self._v),
                   int(k.blue() + (a.blue() - k.blue()) * self._v))
        if not self.isEnabled():
            c.setAlphaF(0.4)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, 11, 11)
        x = r.x() + 3 + (r.width() - 22 - 0) * self._v - (0)
        p.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor(255, 255, 255, 120))
        p.drawEllipse(QRectF(x, r.y() + 3, 16, 16))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.SARI), 2))
            p.drawRoundedRect(QRectF(0, 1, 44, 24), 12, 12)


# --------------------------------------------------------------------------- Ayar bileşenleri
class AyarSatiri(QFrame):
    """ad (govde_k) + açıklama (kucuk) solda, kontrol sağda; değişen alanın solunda sarı nokta."""

    def __init__(self, ad, aciklama="", kontrol: QWidget | None = None, altta=False, parent=None):
        super().__init__(parent)
        self.setObjectName("AyarSatiriF2")
        kok = QHBoxLayout(self)
        kok.setContentsMargins(0, 12, 0, 12)
        kok.setSpacing(12)
        self.nokta = QLabel()
        self.nokta.setFixedSize(8, 8)
        self.nokta.setStyleSheet(f"background:{T.SARI}; border-radius:4px;")
        self.nokta.setVisible(False)
        self.nokta_yer = QWidget()
        self.nokta_yer.setFixedWidth(8)
        ny = QVBoxLayout(self.nokta_yer)
        ny.setContentsMargins(0, 6, 0, 0)
        ny.addWidget(self.nokta, 0, Qt.AlignTop)
        kok.addWidget(self.nokta_yer, 0, Qt.AlignTop)
        self.metinler = QVBoxLayout()
        self.metinler.setSpacing(2)
        self.ad = QLabel(ad)
        self.ad.setWordWrap(True)
        self.ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};")
        self.metinler.addWidget(self.ad)
        self.aciklama = QLabel(aciklama)
        self.aciklama.setWordWrap(True)
        self.aciklama.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        self.aciklama.setVisible(bool(aciklama))
        self.metinler.addWidget(self.aciklama)
        self.kontrol = kontrol
        if altta and kontrol is not None:
            kol = QVBoxLayout()
            kol.setSpacing(10)
            kol.addLayout(self.metinler)
            kol.addWidget(kontrol)
            kok.addLayout(kol, 1)
        else:
            self.kol = QBoxLayout(QBoxLayout.LeftToRight)       # dar alanda kontrol metnin altına iner (dar mod)
            self.kol.setSpacing(10)
            self.kol.setContentsMargins(0, 0, 0, 0)
            self.kol.addLayout(self.metinler, 1)
            if kontrol is not None:
                self.kol.addWidget(kontrol, 0, Qt.AlignVCenter | Qt.AlignRight)
            kok.addLayout(self.kol, 1)
        self._alta_indi = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        k = self.kontrol
        if k is None or not hasattr(self, "kol"):
            return
        gerek = 190 + k.minimumSizeHint().width() + 40
        dar = self.width() < gerek if not self._alta_indi else self.width() < gerek + 24     # küçük histerezis
        if dar != self._alta_indi:
            self._alta_indi = dar
            self.kol.setDirection(QBoxLayout.TopToBottom if dar else QBoxLayout.LeftToRight)
            self.kol.setAlignment(k, (Qt.AlignLeft if dar else (Qt.AlignVCenter | Qt.AlignRight)))

    def degisti(self, b: bool):
        self.nokta.setVisible(b)


class AyarBolumu(QFrame):
    """Kart: büyük başlık (baslik2) + açıklama; satırlar arası 1 px çizgi."""

    def __init__(self, baslik, aciklama="", parent=None):
        super().__init__(parent)
        self.setObjectName("Kart")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(24, 20, 24, 12)
        self._lay.setSpacing(0)
        b = QLabel(baslik)
        b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI};")
        self._lay.addWidget(b)
        if aciklama:
            a = QLabel(aciklama)
            a.setWordWrap(True)
            a.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};")
            self._lay.addSpacing(4)
            self._lay.addWidget(a)
        self._lay.addSpacing(8)
        self._n = 0

    def ekle(self, w: QWidget, ayirac_koy=True):
        if self._n and ayirac_koy:
            self._lay.addWidget(ayirac())
        self._lay.addWidget(w)
        self._n += 1
        return w

    def satir(self, *a, **kw) -> AyarSatiri:
        s = AyarSatiri(*a, **kw)
        self.ekle(s)
        return s

    def layout_(self):
        return self._lay


# --------------------------------------------------------------------------- DosyaDurumu (kontrol listesi)
DOSYA_SIRASI = [
    ("chat_tam.pdf", "file-text", "Bütün chat mesajları (PDF)", False),
    ("en_cok_yazilanlar.pdf", "file-text", "En çok yazılan mesajlar (PDF)", False),
    ("yorumlar", "images", "Videoya düşecek yorum görselleri", False),
    ("meta.json", "file-json", "Olay bilgileri", False),
    ("kesit.mp4", "clapperboard", "Kesit (olay −25 / +10 sn)", False),
    ("kesit_genis.mp4", "clapperboard", "Geniş kesit (−45 / +20 sn)", False),
    ("kapak.jpg", "image", "Kapak resmi (1080x1920)", True),
    ("tepki.mp4", "zap", "Tepki anı (1-2 sn)", True),
    ("ses_ham.m4a", "audio-lines", "Orijinal ses", True),
    ("ses_kurgu.wav", "audio-lines", "Montaj sesi (WAV)", True),
    ("taslak.mp4", "film", "Dikey taslak video", True),
    ("klipler", "film", "İzleyici klipleri (isteğe bağlı)", False),
]


def boyut_metni(b) -> str:
    if not b:
        return ""
    if b >= 1 << 20:
        return f"{b / (1 << 20):.1f} MB".replace(".", ",")
    return f"{max(1, round(b / 1024))} KB"


class _DosyaSatiri(QFrame):
    tiklandi = Signal(str)
    tekrar = Signal(str)

    def __init__(self, ad, ik, aciklama):
        super().__init__()
        self.ad_, self.ik_, self.aciklama_ = ad, ik, aciklama
        self.yol = None
        self.setObjectName("DosyaSatiri")
        self.setFixedHeight(44)
        self.setCursor(Qt.ArrowCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(12)
        self.durum_ik = QLabel()
        self.durum_ik.setFixedSize(20, 20)
        lay.addWidget(self.durum_ik)
        kol = QVBoxLayout()
        kol.setSpacing(0)
        kol.setContentsMargins(0, 6, 0, 6)
        self.baslik = KisaEtiket(ad)
        self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        self.alt = KisaEtiket(aciklama)
        self.alt.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        kol.addWidget(self.baslik)
        kol.addWidget(self.alt)
        lay.addLayout(kol, 1)
        self.boyut = QLabel("")
        self.boyut.setStyleSheet(f"{T.tip_qss('mono')} font-size:12px; color:{T.YAZI2};")
        lay.addWidget(self.boyut)
        self.eylem = Dugme("Aç", "hayalet", "external-link", 36)
        self.eylem.setMinimumWidth(self.eylem.sizeHint().width() + 4)
        self.eylem.clicked.connect(self._ac)
        lay.addWidget(self.eylem)
        self.tekrar_d = Dugme("Tekrar üret", "ikincil", None, 36)
        self.tekrar_d.setMinimumWidth(self.tekrar_d.sizeHint().width() + 4)
        self.tekrar_d.clicked.connect(lambda: self.tekrar.emit(self.ad_))
        self.tekrar_d.hide()
        lay.addWidget(self.tekrar_d)
        self._spin = QVariantAnimation(self)
        self._spin.setStartValue(0)
        self._spin.setEndValue(360)
        self._spin.setDuration(1100)
        self._spin.setLoopCount(-1)
        self._spin.valueChanged.connect(self._don)
        self._durum = ""
        self._stil(False)

    def _stil(self, hover):
        self.setStyleSheet(f"QFrame#DosyaSatiri {{ background:{T.HOVER if hover else 'transparent'}; "
                           f"border-radius:{T.R_GIRIS}px; }}")

    def enterEvent(self, e):
        if self.yol:
            self._stil(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._stil(False)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.yol:
            self._ac()
        super().mouseReleaseEvent(e)

    def _ac(self):
        if self.yol:
            self.tiklandi.emit(self.yol)

    def _don(self, a):
        pm = piksel("loader-2", 20, T.BILGI)
        t = QPixmap(pm.size())
        t.setDevicePixelRatio(pm.devicePixelRatio())
        t.fill(Qt.transparent)
        p = QPainter(t)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w = pm.width() / pm.devicePixelRatio()
        p.translate(w / 2, w / 2)
        p.rotate(a)
        p.translate(-w / 2, -w / 2)
        p.drawPixmap(0, 0, pm)
        p.end()
        self.durum_ik.setPixmap(t)

    def ayarla(self, durum, metin, yol=None, boyut="", ek_ipucu=""):
        """durum: hazir|uretiliyor|bekleniyor|beklemede|hata|yok"""
        self._durum = durum
        self.yol = yol if durum == "hazir" else None
        self.setCursor(Qt.PointingHandCursor if self.yol else Qt.ArrowCursor)
        ikon_ad, renk = {"hazir": ("check-circle-2", T.CANLI), "uretiliyor": ("loader-2", T.BILGI),
                         "bekleniyor": ("hourglass", T.BILGI), "beklemede": ("hourglass", T.YAZI3),
                         "hata": ("x-circle", T.HATA_CERCEVE), "yok": ("alert-circle", T.UYARI)}[durum]
        if durum == "uretiliyor":
            self._spin.start()
        else:
            self._spin.stop()
            self.durum_ik.setPixmap(piksel(ikon_ad, 20, renk))
        self.alt.setTam(metin)
        self.boyut.setText(boyut)
        self.eylem.setVisible(durum == "hazir")
        self.tekrar_d.setVisible(durum in ("hata", "yok") and self.ad_ not in ("kesit.mp4", "klipler/", "klipler"))
        self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI3 if durum == 'beklemede' else T.YAZI}; "
                                  f"background:transparent;")
        self.setToolTip(ek_ipucu or "")


class DosyaDurumu(QWidget):
    """Olay klasörü kontrol listesi. `guncelle(servis_dosya_durumu)` ile beslenir (2 sn'de bir çağrılabilir)."""
    ac = Signal(str)
    tekrar = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.ust = QHBoxLayout()
        self.ust.setSpacing(12)
        self.ozet = QLabel("")
        self.ozet.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        self.cubuk = QFrame()
        self.cubuk.setFixedHeight(4)
        self.cubuk.setStyleSheet(f"background:{T.CIZGI}; border-radius:2px;")
        self._dolu = QFrame(self.cubuk)
        self._dolu.setStyleSheet(f"background:{T.CANLI}; border-radius:2px;")
        self._dolu.setGeometry(0, 0, 0, 4)
        self.ust.addWidget(self.ozet)
        self.ust.addWidget(self.cubuk, 1)
        lay.addLayout(self.ust)
        lay.addSpacing(6)
        self.satirlar = {}
        for ad, ik, aciklama, kesite_bagli in DOSYA_SIRASI:
            s = _DosyaSatiri(ad + "/" if ad in ("yorumlar", "klipler") else ad, ik, aciklama)
            s.tiklandi.connect(self.ac.emit)
            s.tekrar.connect(lambda a: self.tekrar.emit(a.rstrip("/")))
            lay.addWidget(s)
            self.satirlar[ad] = s
        self._oran = 0.0

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._dolu.setGeometry(0, 0, int(self.cubuk.width() * self._oran), 4)

    def guncelle(self, ds, medya_ilerleme=None, kd=None, motor=None):
        """ds: servis.DosyaDurumu | None. medya_ilerleme: (adim_metni, yuzde) | None."""
        if ds is None:
            return
        kal = {k.ad: k for k in ds.kalemler}
        hazir = 0
        kesit_var = ds.kesit_var or bool(kd is not None and kd.durum == "hazir")
        oto = kd is not None and kd.durum in ("kuyrukta", "iniyor", "isleniyor")
        for ad, ik, aciklama, kesite_bagli in DOSYA_SIRASI:
            k = kal.get(ad)
            s = self.satirlar[ad]
            if ad == "klipler":
                n = (kd.klip_sayisi if kd is not None else 0) or (k.adet if k is not None and k.durum == "var" else 0)
                if n:
                    s.ayarla("hazir", f"{n} klip" + (f" · {boyut_metni(k.boyut)}" if k is not None and k.boyut else ""), k.yol if k is not None and k.yol else None,
                             boyut_metni(k.boyut) if k is not None else "")
                else:
                    s.ayarla("yok", "Klip paylaşılmadı", None, "")
                    s.durum_ik.setPixmap(piksel("check", 20, T.YAZI3))
                    s.tekrar_d.hide()
                continue
            if k is None:
                if ad in ("kesit_genis.mp4", "kapak.jpg"):
                    s.ayarla("beklemede" if kesit_var is False else "yok", "Kesit inince hazırlanır" if not kesit_var else "Dosya bulunamadı.")
                else:
                    s.ayarla("yok", "Dosya bulunamadı.")
                continue
            if k.durum == "var":
                hazir += 1
                if ad == "yorumlar":
                    txt = f"Hazır · {k.adet} görsel"
                    s.ayarla("hazir", txt, k.yol, "")
                elif ad == "kesit_genis.mp4" and kd is not None and kd.sure_sn:
                    s.ayarla("hazir", f"Hazır{' · ' + boyut_metni(k.boyut) if k.boyut else ''}", k.yol, boyut_metni(k.boyut))
                else:
                    s.ayarla("hazir", f"Hazır{' · ' + boyut_metni(k.boyut) if k.boyut else ''}", k.yol, boyut_metni(k.boyut))
            elif k.durum == "uretiliyor":
                txt = "Hazırlanıyor…"
                if kesite_bagli and medya_ilerleme:
                    txt = f"Hazırlanıyor… {medya_ilerleme[0]} · %{medya_ilerleme[1]}"
                s.ayarla("uretiliyor", txt)
            elif k.durum == "hata":
                s.ayarla("hata", "Üretilemedi: " + (B.kisalt(k.mesaj, 80) or "bilinmeyen sorun"), None, "", k.mesaj)
            else:  # yok
                if ad in ("kesit.mp4", "kesit_genis.mp4"):
                    if oto or (kd is not None and kd.durum == "vod_bekleniyor"):
                        from arayuz.ortak.kesit import cip_stili
                        st = cip_stili(kd, motor)
                        s.ayarla("bekleniyor", "Kesit otomatik iniyor." + ("" if kd.durum != "iniyor" else f" %{int(kd.yuzde)}"), None, "", st.ipucu)
                    elif kd is not None and kd.durum in ("basarisiz",):
                        s.ayarla("hata", "Üretilemedi: " + (kd.hata_kisa or "bilinmeyen sorun"), None, "", kd.hata)
                    elif motor is not None and getattr(motor, "durum", "") == "kapali":
                        s.ayarla("bekleniyor", "Kesit bekleniyor — Kick'te klip al, inince sorulur.", None, "",
                                 "Kesit bekleniyor. Kick'te klip al, indirilenler klasörüne gelince otomatik sorulur.")
                    else:
                        s.ayarla("yok", "Kesit alınmadı. Elle ekleyebilir ya da Kesiti Al diyebilirsin.", None, "")
                elif kesite_bagli and not kesit_var:
                    s.ayarla("beklemede", "Kesit inince hazırlanır")
                elif kesite_bagli and ds.uretiliyor:
                    s.ayarla("uretiliyor", "Hazırlanıyor…")
                else:
                    s.ayarla("yok", "Dosya bulunamadı.")
        say = [x for x in DOSYA_SIRASI if x[0] != "klipler"]
        toplam = len(say)
        self.ozet.setText(f"{hazir}/{toplam} hazır")
        self._oran = hazir / toplam
        self._dolu.setGeometry(0, 0, int(self.cubuk.width() * self._oran), 4)
