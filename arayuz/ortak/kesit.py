"""Otomatik kesit görsel bileşenleri (tasarım §16.1, §16.2): KesitCipi, KapakKucuk (+hover önizleme), çizim yardımcıları.
Tablo (elle çizim) ve widget'lar aynı `cip_stili` / `pilula_ciz` / `kapak_ciz` işlevlerini kullanır."""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.ikon import ikon, piksel


# --------------------------------------------------------------------------- stil
@dataclass
class CipStili:
    durum: str = "yok"
    ikon: str = "clapperboard"
    ikon_renk: str = T.KAPALI
    metin: str = "Kesit yok"
    ikinci: str = ""
    zemin: QColor | None = None
    cerceve: QColor | None = None
    yazi: str = T.YAZI
    ipucu: str = ""
    eylem: str = ""            # "tekrar" | "al" | ""
    yuzde: int | None = None   # iniyor: ilerleme çizgisi
    donen: bool = False


def _sa(hex6, a):
    return T.renk_a(hex6, a)


def saat_dk(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts)) if ts else ""


def _boyut_mb(b: int) -> str:
    if b >= 10 ** 9:
        return f"{B.sayi(b / 1e9, 1)} GB"
    return f"{B.sayi(b / 1e6, 0 if b >= 1e7 else 1)} MB"


def boyut_metni(b: int) -> str:
    return _boyut_mb(int(b or 0))


def cip_stili(d, motor=None, yayinci: str = "", simdi: float | None = None) -> CipStili:
    """KesitDurumu (+ MotorDurumu) -> çip görünümü (§16.1 tablosu)."""
    from arayuz.kesit_depo import kalite_kisa
    simdi = simdi or time.time()
    s = d.durum
    internet = True if motor is None else getattr(motor, "internet_var", True)
    if s == "kuyrukta":
        ik = "Birazdan başlar" if d.sira == 1 else "Sırası gelince başlar"
        if not internet:
            ik = "İnternet gelince başlar"
        return CipStili(s, "hourglass", T.BILGI, f"Kuyrukta · sıra {d.sira}" if d.sira else "Kuyrukta", ik, _sa(T.BILGI, .14), None, T.YAZI,
                        "Aynı anda tek kesit iner. Güç puanı yüksek olan önce alınır.")
    if s == "iniyor":
        ik = ""
        if d.hiz_bps > 0:
            ik = f"{B.sayi(d.hiz_bps / 1e6, 1)} MB/sn"
            if d.kalan_sn > 0:
                ik += f" · ~{int(d.kalan_sn)} sn kaldı"
        return CipStili(s, "download", T.BILGI, f"İniyor %{int(d.yuzde)}", ik, _sa(T.BILGI, .14), None, T.YAZI, "Kesit indiriliyor.",
                        yuzde=int(d.yuzde))
    if s == "isleniyor":
        ik = {"dogrulaniyor": "Doğrulanıyor…", "kapak": "Kapak çıkarılıyor…", "taslak": "Taslak hazırlanıyor…"}.get(d.asama, "Dosyalar hazırlanıyor…")
        return CipStili(s, "loader-2", T.BILGI, "İşleniyor", ik, _sa(T.BILGI, .14), None, T.YAZI, "İndirme bitti, dosyalar hazırlanıyor.", donen=True)
    if s == "hazir":
        ik = " · ".join(x for x in (d.kalite, _boyut_mb(d.boyut_bayt) if d.boyut_bayt else "") if x)
        if d.alt_kalite:
            return CipStili(s, "alert-triangle", T.UYARI, f"Hazır · {kalite_kisa(d.kalite)}", "Alt kalite kullanıldı", _sa(T.UYARI, .14),
                            _sa(T.UYARI, .4), T.YAZI, "En yüksek kalite alınamadı, bir alt kalite kullanıldı. [Kesiti yeniden al] ile tekrar denenebilir.")
        return CipStili(s, "check-circle-2", T.CANLI, "Hazır", ik, _sa(T.CANLI, .12), None, T.YAZI, "Kesit hazır.")
    if s == "basarisiz":
        return CipStili(s, "x-circle", T.HATA_CERCEVE, "Başarısız", d.hata_kisa or "Beklenmeyen hata", QColor(T.HATA_ZEMIN), QColor(T.HATA_CERCEVE),
                        T.HATA_YAZI, ((d.hata or d.hata_kisa or "Beklenmeyen hata") + "\nTekrar dene ile yeniden alabilirsin."), "tekrar")
    if s == "engel":
        dk = max(1, math.ceil((d.engel_bitis - simdi) / 60)) if d.engel_bitis else (getattr(motor, "engel_bitis", 0) and
                                                                                    max(1, math.ceil((motor.engel_bitis - simdi) / 60))) or 30
        bit = d.engel_bitis or getattr(motor, "engel_bitis", 0)
        return CipStili(s, "shield-alert", T.UYARI, f"Engel · {dk} dk", f"{saat_dk(bit)}'te yeniden denenecek" if bit else "", _sa(T.UYARI, .14),
                        _sa(T.UYARI, .4), T.YAZI, "Kick indirmeyi engelledi. Kibar kalmak için 30 dk bekleniyor.")
    if s == "duraklatildi":
        kul = getattr(motor, "neden", "") == "kullanici"
        return CipStili(s, "pause", T.UYARI, "Duraklatıldı", "Sen duraklattın" if kul else "Otomatik kesit duraklatıldı", _sa(T.UYARI, .14),
                        _sa(T.UYARI, .4), T.YAZI, "Devam edilince sıradaki kesitler inmeye başlar.")
    if s == "vod_bekleniyor":
        return CipStili(s, "hourglass", T.BILGI, "VOD bekleniyor", f"Sonraki deneme {saat_dk(d.sonraki_deneme)}" if d.sonraki_deneme else "",
                        _sa(T.BILGI, .14), None, T.YAZI, "Yayın henüz kaydedilmedi. Kayıt hazır olunca otomatik denenir.", "tekrar")
    if s == "kapali":
        genel = motor is not None and getattr(motor, "durum", "") == "kapali"
        ad = B.gosterim_adi(yayinci) if yayinci else ""
        return CipStili(s, "power", T.KAPALI, "Kapalı", "Otomatik kesit kapalı" if (genel or not ad) else f"{ad} için kapalı", None, QColor(T.CIZGI), T.YAZI2,
                        "Otomatik kesit bu yayıncı için kapalı. Yine de alabilirsin.", "al")
    return CipStili("yok", "clapperboard", T.KAPALI, "Kesit yok", "Elle ekleyebilirsin", None, QColor(T.CIZGI), T.YAZI,
                    "Bu olay için otomatik kesit planlanmadı.", "al")


# --------------------------------------------------------------------------- pilula çizimi
def pilula_font(buyuk: bool) -> QFont:
    return T.font(14 if buyuk else 12, 600)


def pilula_olcu(st: CipStili, buyuk=False) -> int:
    ik = 16 if buyuk else 14
    return 10 + ik + 6 + QFontMetrics(pilula_font(buyuk)).horizontalAdvance(st.metin) + 10 + 2


def pilula_ciz(p: QPainter, x: float, y: float, st: CipStili, buyuk=False, aci=0.0) -> int:
    """(x, y) sol üst; yükseklik 24 / 32. Dönüş: genişlik."""
    h = 32 if buyuk else 24
    ik = 16 if buyuk else 14
    w = pilula_olcu(st, buyuk)
    kutu = QRectF(x + .5, y + .5, w - 1, h - 1)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    if st.zemin is not None or st.cerceve is not None:
        p.setPen(QPen(st.cerceve, 1) if st.cerceve is not None else Qt.NoPen)
        p.setBrush(st.zemin if st.zemin is not None else Qt.NoBrush)
        p.drawRoundedRect(kutu, h / 2, h / 2)
    pm = piksel(st.ikon, ik, st.ikon_renk)
    iy = y + (h - ik) / 2
    if st.donen and aci:
        p.translate(x + 10 + ik / 2, y + h / 2)
        p.rotate(aci)
        p.drawPixmap(QPointF(-ik / 2, -ik / 2), pm)
        p.resetTransform()
    else:
        p.drawPixmap(QPointF(x + 10, iy), pm)
    p.setFont(pilula_font(buyuk))
    p.setPen(QColor(st.yazi))
    p.drawText(QRectF(x + 10 + ik + 6, y, w, h), Qt.AlignVCenter | Qt.AlignLeft, st.metin)
    if st.yuzde is not None:        # 2 px ilerleme çizgisi, çipin altında
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.BILGI))
        p.drawRoundedRect(QRectF(x + 8, y + h - 2.5, max(0, (w - 16) * st.yuzde / 100.0), 2), 1, 1)
    p.restore()
    return w


class _Donus(QTimer):
    """Dönen ikonlar için ortak 70 ms zamanlayıcı (en az bir dinleyen varken çalışır)."""
    aci = 0.0

    def __init__(self):
        super().__init__()
        self.setInterval(70)
        self.dinleyenler = set()
        self.timeout.connect(self._tik)

    def _tik(self):
        _Donus.aci = (_Donus.aci + 30) % 360
        for w in list(self.dinleyenler):
            try:
                w.update()
            except RuntimeError:
                self.dinleyenler.discard(w)

    def ekle(self, w):
        self.dinleyenler.add(w)
        if not self.isActive():
            self.start()

    def cikar(self, w):
        self.dinleyenler.discard(w)
        if not self.dinleyenler:
            self.stop()


_donus_nesnesi: _Donus | None = None


def donus() -> _Donus:
    global _donus_nesnesi
    if _donus_nesnesi is None:
        _donus_nesnesi = _Donus()
    return _donus_nesnesi


def aci() -> float:
    return _Donus.aci


# --------------------------------------------------------------------------- KesitCipi
class _Pilula(QWidget):
    def __init__(self, buyuk=False, parent=None):
        super().__init__(parent)
        self.buyuk = buyuk
        self.st = cip_stili(_bos())
        self.setFixedHeight(32 if buyuk else 24)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._don = False

    def ata(self, st: CipStili):
        self.st = st
        self.setFixedWidth(pilula_olcu(st, self.buyuk))
        self.setToolTip(st.ipucu)
        if st.donen != self._don:
            self._don = st.donen
            (donus().ekle if st.donen else donus().cikar)(self)
        self.update()

    def hideEvent(self, e):
        if self._don:
            donus().cikar(self)
        super().hideEvent(e)

    def showEvent(self, e):
        if self._don:
            donus().ekle(self)
        super().showEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        pilula_ciz(p, 0, 0, self.st, self.buyuk, aci())


def _bos():
    from arayuz.kesit_depo import KesitDurumu
    return KesitDurumu()


class KesitCipi(QWidget):
    """Kesit durum çipi + (varsa) eylem düğmesi + ikinci satır. `eylem(str)`: "tekrar" | "al"."""
    eylem = Signal(str)

    def __init__(self, boyut="satir", ikinci_satir=True, parent=None):
        super().__init__(parent)
        self.buyuk = boyut == "buyuk"
        self.ikinci_goster = ikinci_satir
        self.eylem_acik = True
        self.st = cip_stili(_bos())
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        ust = QHBoxLayout()
        ust.setContentsMargins(0, 0, 0, 0)
        ust.setSpacing(6)
        self.pil = _Pilula(self.buyuk)
        ust.addWidget(self.pil)
        self.dugme = QPushButton()
        self.dugme.setCursor(Qt.PointingHandCursor)
        self.dugme.clicked.connect(lambda: self.eylem.emit(self.st.eylem))
        ust.addWidget(self.dugme)
        ust.addStretch(1)
        v.addLayout(ust)
        from arayuz.ortak.bilesenler2 import KisaEtiket
        self.alt = KisaEtiket("")
        self.alt.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        v.addWidget(self.alt)
        self.alt.setVisible(ikinci_satir)
        self._renk_ata()

    def _renk_ata(self):
        self.dugme.setProperty("tur", "hayalet")

    def ata(self, d, motor=None, yayinci="", ikinci_satir_metni=None):
        st = cip_stili(d, motor, yayinci)
        self.st = st
        self.pil.ata(st)
        if st.eylem:
            ad, ip, ik = ("Tekrar dene", "Tekrar dene", "refresh-cw") if st.eylem == "tekrar" else ("Kesiti al", "Kesiti şimdi al", "download")
            if self.buyuk:
                self.dugme.setText("Tekrar Dene" if st.eylem == "tekrar" else "Kesiti Al")
                self.dugme.setProperty("tur", "ikincil")
                self.dugme.setFixedHeight(36)
                self.dugme.setMinimumWidth(0)
                self.dugme.setMaximumWidth(16777215)
                self.dugme.setIcon(ikon(ik, 16, T.YAZI))
                self.dugme.setIconSize(QSize(16, 16))
                self.dugme.setToolTip(ip)
            else:
                self.dugme.setText("")
                self.dugme.setProperty("tur", "hayalet")
                self.dugme.setProperty("ikonlu", "true")
                self.dugme.setFixedSize(28, 28)
                self.dugme.setIcon(ikon(ik, 16, T.YAZI2))
                self.dugme.setIconSize(QSize(16, 16))
                self.dugme.setToolTip(ip)
            self.dugme.setAccessibleName(ad)
            self.dugme.style().unpolish(self.dugme)
            self.dugme.style().polish(self.dugme)
            if self.buyuk:
                self.dugme.setFixedWidth(self.dugme.sizeHint().width() + 4)
        self.dugme.setVisible(bool(st.eylem) and self.eylem_acik)
        t = st.ikinci if ikinci_satir_metni is None else ikinci_satir_metni
        self.alt.setTam(t)
        self.alt.setVisible(self.ikinci_goster and bool(t))

    def stil_ata(self, st):
        """Hazır stili doğrudan uygula (özel metin için)."""
        self.st = st
        self.pil.ata(st)

    def sizeHint(self):
        return QSize(self.pil.width() + (40 if self.st.eylem else 0), 24 + (18 if self.alt.isVisible() else 0))


# --------------------------------------------------------------------------- kapak
_pm_onbellek: dict = {}


def kapak_yolu(d) -> str:
    for y in (getattr(d, "kapak_kucuk_yol", ""), getattr(d, "kapak_yol", "")):
        if y and os.path.isfile(y):
            return y
    return ""


def kapak_pixmap(yol: str, w: int, h: int, dpr: float = 1.0) -> QPixmap | None:
    """Kapak, w x h'ye KeepAspectRatioByExpanding ile kırpılmış (önbellekli)."""
    if not yol:
        return None
    try:
        mt = os.stat(yol).st_mtime_ns
    except OSError:
        return None
    k = (yol, mt, w, h, dpr)
    pm = _pm_onbellek.get(k)
    if pm is None:
        src = QPixmap(yol)
        if src.isNull():
            return None
        pw, ph = int(w * dpr), int(h * dpr)
        s = src.scaled(pw, ph, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        pm = s.copy((s.width() - pw) // 2, (s.height() - ph) // 2, pw, ph)
        pm.setDevicePixelRatio(dpr)
        if len(_pm_onbellek) > 120:      # üst sınır (bellek)
            _pm_onbellek.clear()
        _pm_onbellek[k] = pm
    return pm


_YER = {"kuyrukta": ("hourglass", T.BILGI), "iniyor": ("loader-2", T.BILGI), "isleniyor": ("loader-2", T.BILGI), "basarisiz": ("x-circle", T.HATA_CERCEVE),
        "engel": ("hourglass", T.UYARI), "duraklatildi": ("hourglass", T.UYARI), "vod_bekleniyor": ("hourglass", T.BILGI),
        "yok": ("image-off", T.YAZI3), "kapali": ("image-off", T.YAZI3), "hazir": ("image-off", T.YAZI3)}


def kapak_ciz(p: QPainter, r: QRectF, d, hover=False, aci_=0.0):
    """Kapak küçük resmi ya da durum yer tutucusu (r: hedef dikdörtgen)."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    yol = QPainterPath()
    yol.addRoundedRect(r.adjusted(.5, .5, -.5, -.5), T.R_KUCUK, T.R_KUCUK)
    p.fillPath(yol, QColor(T.YUKSELTILMIS))
    ky = kapak_yolu(d)
    pm = kapak_pixmap(ky, int(r.width()), int(r.height()), p.device().devicePixelRatioF() if p.device() else 1.0) if ky else None
    if pm is not None:
        p.setClipPath(yol)
        p.drawPixmap(r.topLeft(), pm)
        p.setClipping(False)
    else:
        ik, renk = _YER.get(d.durum, _YER["yok"])
        sz = 16 if r.width() >= 28 else 12
        c = r.center()
        pmi = piksel(ik, sz, renk)
        if d.durum in ("iniyor", "isleniyor"):
            p.translate(c)
            p.rotate(aci_)
            p.drawPixmap(QPointF(-sz / 2, -sz / 2), pmi)
            p.resetTransform()
        else:
            p.drawPixmap(QPointF(c.x() - sz / 2, c.y() - sz / 2), pmi)
    if hover and pm is not None:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        c = r.center()
        rr = min(10, r.width() / 3)
        p.drawEllipse(c, rr, rr)
        p.drawPixmap(QPointF(c.x() - 7, c.y() - 7), piksel("play", 14, "#FFFFFF"))
    p.setPen(QPen(QColor(T.CIZGI), 1))
    p.setBrush(Qt.NoBrush)
    p.drawPath(yol)
    p.restore()


class KapakOnizleme(QFrame):
    """Hover'da 144x256 büyük kapak + 'Kapak · tepki anı' (400 ms gecikmeli çağrılır)."""
    _tek: "KapakOnizleme | None" = None

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet(f"QFrame {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        self.res = QLabel()
        self.res.setFixedSize(144, 256)
        v.addWidget(self.res)
        et = QLabel("Kapak · tepki anı")
        et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; border:none; background:transparent;")
        et.setAlignment(Qt.AlignCenter)
        v.addWidget(et)

    @classmethod
    def goster(cls, genel_konum, yol: str):
        pm = kapak_pixmap(yol, 144, 256, 2.0)
        if pm is None:
            return
        if cls._tek is None:
            cls._tek = KapakOnizleme()
        o = cls._tek
        o.res.setPixmap(pm)
        o.adjustSize()
        from PySide6.QtGui import QGuiApplication
        ekran = QGuiApplication.screenAt(genel_konum) or QGuiApplication.primaryScreen()
        g = ekran.availableGeometry()
        x = min(genel_konum.x() + 16, g.right() - o.width() - 4)
        y = min(max(g.top() + 4, genel_konum.y() - o.height() // 2), g.bottom() - o.height() - 4)
        o.move(x, y)
        o.show()

    @classmethod
    def gizle(cls):
        if cls._tek is not None:
            cls._tek.hide()


class KapakKucuk(QWidget):
    """9:16 kapak (kart görünümü ve listeler için). `tiklandi` yayar; hover'da 144x256 önizleme."""
    tiklandi = Signal()

    def __init__(self, boy=128, parent=None):
        super().__init__(parent)
        self.boy = boy
        self.setFixedSize(round(boy * 9 / 16), boy)
        self.d = _bos()
        self._hover = False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(400)
        self._t.timeout.connect(self._onizle)
        self._don = False

    def ata(self, d):
        self.d = d
        don = d.durum in ("iniyor", "isleniyor") and not kapak_yolu(d)
        if don != self._don:
            self._don = don
            (donus().ekle if don else donus().cikar)(self)
        self.update()

    def _onizle(self):
        from PySide6.QtGui import QCursor
        y = kapak_yolu(self.d)
        if self._hover and y:
            KapakOnizleme.goster(QCursor.pos(), y)

    def enterEvent(self, e):
        self._hover = True
        self._t.start()
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self._t.stop()
        KapakOnizleme.gizle()
        self.update()

    def hideEvent(self, e):
        KapakOnizleme.gizle()
        if self._don:
            donus().cikar(self)
        super().hideEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            KapakOnizleme.gizle()
            self.tiklandi.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        kapak_ciz(p, QRectF(0, 0, self.width(), self.height()), self.d, self._hover, aci())
