"""Bildirimler: Toast + ToastYoneticisi (sağ altta) ve BildirimCekmecesi (zil, sağdan 380 px) — tasarım §10.

ToastYoneticisi(ana_pencere): `goster(tur, metin, eylemler=None, baslik=None)`; tur: basari | bilgi | uyari | hata | an.
`yeni_an(olay)` "Yeni an yakalandı" toast'ı (Kick'te aç / Detay); sinyaller `kickIstegi(olay)`, `detayIstegi(olay)`.
BildirimCekmecesi(ana_pencere): `ac()`, `kapat()`, `yenile()` (thread'de okur), `okunmamis` sinyali (zil rozeti için).
"""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, QSettings, Qt, QTimer, Signal)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from arayuz import depo_f2 as D
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (AkisDuzeni, Dugme, KisaEtiket, BosDurum, IskeletListe, dugme_kilitle, ikon_dugme,
                                      temizle)
from arayuz.ortak.ikon import piksel

_TUR = {"basari": (T.CANLI, "check-circle-2"), "bilgi": (T.BILGI, "info"), "uyari": (T.UYARI, "alert-triangle"),
        "hata": (T.HATA_CERCEVE, "x-circle"), "an": (T.SARI, "zap")}
TOAST_EN = 380
EN_COK = 3


class Toast(QFrame):
    kapandi = Signal(object)

    def __init__(self, tur, metin, eylemler=None, baslik=None, tikla=None, sure=6000, parent=None):
        super().__init__(parent)
        renk, ik = _TUR.get(tur, _TUR["bilgi"])
        self.tur = tur
        self._tikla = tikla
        self._sure = 0 if tur == "hata" else sure
        self.setObjectName("ToastF2")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(TOAST_EN)
        self.setStyleSheet(f"QFrame#ToastF2 {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; "
                           f"border-radius:{T.R_KART}px; }}")
        g = QGraphicsDropShadowEffect(self)
        g.setBlurRadius(24)
        g.setOffset(0, 8)
        g.setColor(QColor(0, 0, 0, 102))
        self.setGraphicsEffect(g)
        dis = QHBoxLayout(self)
        dis.setContentsMargins(0, 0, 0, 0)
        dis.setSpacing(0)
        serit = QFrame()
        serit.setFixedWidth(4)
        serit.setStyleSheet(f"background:{renk}; border-top-left-radius:{T.R_KART}px; border-bottom-left-radius:{T.R_KART}px; "
                            f"border:none;")
        dis.addWidget(serit)
        ic = QHBoxLayout()
        ic.setContentsMargins(12, 12, 8, 12)
        ic.setSpacing(10)
        dis.addLayout(ic, 1)
        i = QLabel()
        i.setPixmap(piksel(ik, 20, renk))
        i.setFixedSize(20, 20)
        i.setStyleSheet("background:transparent;")
        ic.addWidget(i, 0, Qt.AlignTop)
        kol = QVBoxLayout()
        kol.setSpacing(4)
        if baslik:
            b = QLabel(baslik)
            b.setWordWrap(True)
            b.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
            kol.addWidget(b)
        m = QLabel(metin)
        m.setWordWrap(True)
        m.setStyleSheet(f"{T.tip_qss('govde_k' if not baslik else 'govde')} color:{T.YAZI if not baslik else T.YAZI2}; "
                        f"background:transparent;")
        kol.addWidget(m)
        if eylemler:
            w = QWidget()
            w.setStyleSheet("background:transparent;")
            ak = AkisDuzeni(w, 8, 6)
            for ad, cb in eylemler:
                d = Dugme(ad, "ikincil", "external-link" if "Kick" in ad else None, 36)
                d.clicked.connect(lambda _=False, cb=cb: (cb(), self.kapat()))
                ak.addWidget(dugme_kilitle(d))
            kol.addSpacing(2)
            kol.addWidget(w)
        ic.addLayout(kol, 1)
        x = ikon_dugme("x", "Kapat", "hayalet", 32)
        x.clicked.connect(self.kapat)
        ic.addWidget(x, 0, Qt.AlignTop)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.kapat)
        self._anim = None
        self.setCursor(Qt.PointingHandCursor if tikla else Qt.ArrowCursor)

    def _boyutla(self):
        """Yükseklik içeriğe göre (kelime kaydıran etiketler için heightForWidth)."""
        l = self.layout()
        h = max(self.sizeHint().height(), l.totalHeightForWidth(TOAST_EN) if l.hasHeightForWidth() else 0)
        self.setFixedHeight(h)

    def baslat(self):
        if self._sure:
            self._t.start(self._sure)

    def enterEvent(self, e):
        self._t.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if self._sure:
            self._t.start(2500)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._tikla and e.button() == Qt.LeftButton:
            cb = self._tikla
            self.kapat()
            cb()
        super().mouseReleaseEvent(e)

    def kapat(self):
        self._t.stop()
        self.kapandi.emit(self)


class ToastYoneticisi(QObject):
    kickIstegi = Signal(object)
    detayIstegi = Signal(object)

    def __init__(self, ana: QWidget):
        super().__init__(ana)
        self.ana = ana
        self.liste: list[Toast] = []
        ana.installEventFilter(self)

    def eventFilter(self, o, e):
        if o is self.ana and e.type() in (QEvent.Resize, QEvent.Move):
            self._diz(anim=False)
        return False

    def goster(self, tur, metin, eylemler=None, baslik=None, tikla=None, sure=6000, anahtar=None):
        if anahtar:                                  # aynı konudaki eski toast'lar yığılmasın
            for eski in [x for x in self.liste if getattr(x, "anahtar", None) == anahtar]:
                self._kaldir(eski)
        t = Toast(tur, metin, eylemler, baslik, tikla, sure, self.ana)
        t.anahtar = anahtar
        t.kapandi.connect(self._kaldir)
        self.liste.append(t)
        while len(self.liste) > EN_COK:
            self._kaldir(self.liste[0])
        t._boyutla()
        t.show()
        t.raise_()
        self._diz(anim=True, yeni=t)
        t.baslat()
        return t

    def yeni_an(self, olay):
        vod = f" · VOD'da {olay.vod_zamani}" if getattr(olay, "vod_zamani", None) else ""
        enc = ""
        if getattr(olay, "en_cok_yazilanlar", None):
            from arayuz.ortak.bilesenler2 import metin_temiz
            e = olay.en_cok_yazilanlar[0]
            enc = f" · {metin_temiz(e.metin)} ×{e.adet}"
        return self.goster("an", f"{B.kat(olay.puan)} · {olay.saat}{enc}{vod}",
                           [("Kick'te aç", lambda: self.kickIstegi.emit(olay)), ("Detay", lambda: self.detayIstegi.emit(olay))],
                           baslik=f"Yeni an yakalandı · {B.gosterim_adi(olay.yayinci)}", tikla=lambda: self.detayIstegi.emit(olay))

    def gizle(self, g: bool):
        """Çekmece açıkken toast'lar görünmez (kapanınca geri gelir)."""
        for t in self.liste:
            t.setVisible(not g)

    def _kaldir(self, t):
        if t not in self.liste:
            return
        self.liste.remove(t)
        t.hide()
        t.deleteLater()
        self._diz(anim=True)

    def _ust_ofset(self):
        """Uyarı bandının ve üst çubuğun altı (toast'lar bantları örtmesin)."""
        y = 0
        kat = getattr(self.ana, "ust_katman", None)
        if kat is not None and kat.isVisible():
            y += kat.height() + 8                      # üst katmandaki uyarı kartının altına dizilir (örtmez)
        return y + T.UST_YUKSEKLIK + 12

    def _diz(self, anim=True, yeni=None):
        sag = self.ana.width() - 24
        y = self._ust_ofset()
        for t in reversed(self.liste):
            t._boyutla()
            hedef = QPoint(sag - t.width(), y)
            if anim and t is yeni:
                t.move(hedef + QPoint(40, 0))
            if anim:
                a = QPropertyAnimation(t, b"pos", t)
                a.setDuration(T.HAREKET_YAVAS if t is yeni else T.HAREKET_NORMAL)
                a.setEasingCurve(QEasingCurve.OutCubic)
                a.setEndValue(hedef)
                a.start()
                t._anim = a
            else:
                t.move(hedef)
            y += t.height() + 8


# --------------------------------------------------------------------------- zil çekmecesi
_TUR_IKON = {"olay": ("zap", T.SARI), "olay_guncelle": ("zap", T.SARI), "adres_degisti": ("alert-triangle", T.HATA_CERCEVE),
             "webhook_kapali": ("x-circle", T.HATA_CERCEVE), "baglanti": ("wifi-off", T.HATA_CERCEVE),
             "sessizlik": ("alert-triangle", T.UYARI), "uyari": ("info", T.UYARI), "klip_bulundu": ("film", T.BILGI),
             "kesit_hazir": ("check-circle-2", T.CANLI), "kesit_basarisiz": ("x-circle", "#FF7A90"),
             "kesit_duraklatildi": ("pause", T.UYARI)}


def kisa_metin(b) -> str:
    """Zil kaydındaki metni kısalt/düzelt (büyük harfle yazılmış uzun metinler normale çevrilir)."""
    if b.tur == "adres_degisti":
        return "Webhook adresi değişti — Kick'e yeni adresi gir."
    if b.tur == "webhook_kapali":
        return "Kick webhook'u kapattı. Mesaj gelmiyor."
    m = b.metin or ""
    harf = [c for c in m if c.isalpha()]
    if harf and sum(c.isupper() for c in harf) / len(harf) > 0.35:
        m = m.lower().capitalize()
    return m if len(m) <= 140 else m[:137] + "…"


class _BildirimSatiri(QFrame):
    tiklandi = Signal(object)

    def __init__(self, b, okunmamis):
        super().__init__()
        self.b = b
        self.setObjectName("BildirimSatiri")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"QFrame#BildirimSatiri {{ background:transparent; border-radius:{T.R_GIRIS}px; }}"
                           f"QFrame#BildirimSatiri:hover {{ background:{T.HOVER}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 10, 8, 10)
        h.setSpacing(10)
        nokta = QLabel()
        nokta.setFixedSize(8, 8)
        nokta.setStyleSheet(f"background:{T.MARKA if okunmamis else 'transparent'}; border-radius:4px;")
        h.addWidget(nokta, 0, Qt.AlignTop)
        ik, renk = _TUR_IKON.get(b.tur, ("info", T.YAZI2))
        i = QLabel()
        i.setPixmap(piksel(ik, 18, renk))
        i.setFixedSize(18, 18)
        h.addWidget(i, 0, Qt.AlignTop)
        kol = QVBoxLayout()
        kol.setSpacing(2)
        m = QLabel(kisa_metin(b))
        m.setToolTip(b.metin)
        m.setWordWrap(True)
        m.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent;")
        z = QLabel(B.goreli(b.zaman))
        z.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        kol.addWidget(m)
        kol.addWidget(z)
        h.addLayout(kol, 1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tiklandi.emit(self.b)
        super().mouseReleaseEvent(e)


class _Perde(QWidget):
    tiklandi = Signal()

    def paintEvent(self, e):
        from PySide6.QtGui import QPainter
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 120))

    def mouseReleaseEvent(self, e):
        self.tiklandi.emit()


class BildirimCekmecesi(QWidget):
    okunmamis = Signal(int)
    olayAcIstegi = Signal(str, int)           # tarih, no
    gezinIstegi = Signal(str, dict)
    klipIstegi = Signal(dict)
    acildi = Signal()
    kapandi = Signal()

    def __init__(self, ana: QWidget):
        super().__init__(ana)
        self.ana = ana
        self._acik = False
        self._liste = []
        self._feed = []
        self._yerel = []
        self._ayar = QSettings("OlayAni", "arayuz")
        self._son_okunan = float(self._ayar.value("bildirim/son_okunan", 0) or 0)
        self.perde = _Perde(ana)
        self.perde.tiklandi.connect(self.kapat)
        self.perde.hide()
        self.setObjectName("Cekmece")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#Cekmece {{ background:{T.YUKSELTILMIS}; border-left:1px solid {T.CIZGI_GUCLU}; }}")
        g = QGraphicsDropShadowEffect(self)
        g.setBlurRadius(48)
        g.setOffset(0, 16)
        g.setColor(QColor(0, 0, 0, 153))
        self.setGraphicsEffect(g)
        kok = QVBoxLayout(self)
        kok.setContentsMargins(16, 16, 8, 16)
        kok.setSpacing(12)
        ust = QHBoxLayout()
        b = QLabel("Bildirimler")
        b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        ust.addWidget(b)
        ust.addStretch()
        self.hepsi = Dugme("Hepsini okundu yap", "hayalet", None, 36)
        self.hepsi.clicked.connect(self.hepsini_okundu_yap)
        ust.addWidget(dugme_kilitle(self.hepsi))
        x = ikon_dugme("x", "Kapat (Esc)", "hayalet", 36)
        x.clicked.connect(self.kapat)
        ust.addWidget(x)
        kok.addLayout(ust)
        self.kaydirma = QScrollArea()
        self.kaydirma.setWidgetResizable(True)
        self.kaydirma.setFrameShape(QFrame.NoFrame)
        self.icerik = QWidget()
        self.icerik.setStyleSheet("background:transparent;")
        self.il = QVBoxLayout(self.icerik)
        self.il.setContentsMargins(0, 0, 8, 0)
        self.il.setSpacing(2)
        self.kaydirma.setWidget(self.icerik)
        kok.addWidget(self.kaydirma, 1)
        self.setFixedWidth(TOAST_EN)
        self.hide()
        ana.installEventFilter(self)
        self._anim = None
        self._yukleniyor = False

    # ---- konum
    def eventFilter(self, o, e):
        if o is self.ana and e.type() == QEvent.Resize:
            self.perde.setGeometry(self.ana.rect())
            self.setFixedHeight(self.ana.height())
            if self._acik:
                self.move(self.ana.width() - self.width(), 0)
        elif o is self.ana and e.type() == QEvent.KeyPress and self._acik and e.key() == Qt.Key_Escape:
            self.kapat()
            return True
        return False

    def acik_mi(self):
        return self._acik

    def ac(self):
        if self._acik:
            return
        self._acik = True
        self.acildi.emit()
        self.perde.setGeometry(self.ana.rect())
        self.perde.show()
        self.perde.raise_()
        self.setFixedHeight(self.ana.height())
        self.show()
        self.raise_()
        self.yenile()
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(T.HAREKET_YAVAS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.setStartValue(QPoint(self.ana.width(), 0))
        self._anim.setEndValue(QPoint(self.ana.width() - self.width(), 0))
        self._anim.start()
        self.setFocus()

    def kapat(self):
        if not self._acik:
            return
        self._acik = False
        self.kapandi.emit()
        self.perde.hide()
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(T.HAREKET_NORMAL)
        self._anim.setEasingCurve(QEasingCurve.InCubic)
        self._anim.setEndValue(QPoint(self.ana.width(), 0))
        self._anim.finished.connect(self.hide)
        self._anim.start()
        # kapatınca görülenler okundu sayılır
        self._okundu_isaretle()

    def degistir(self):
        (self.kapat if self._acik else self.ac)()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.kapat()
        else:
            super().keyPressEvent(e)

    # ---- veri
    def yenile(self):
        if self._yukleniyor:
            return
        self._yukleniyor = True
        D.arka(D.bildirim_akisi, 50, ok=self._geldi, hata=self._hata)

    def _hata(self, e):
        self._yukleniyor = False
        if self._acik:
            temizle(self.il)
            self.il.addWidget(BosDurum("alert-circle", "Bildirimler okunamadı.", D.hata_metni(e),
                                       ("Tekrar dene", self.yenile)))

    def _geldi_disaridan(self, liste):
        self._geldi(liste)

    def yerel_ekle(self, b):
        """Toast olarak gösterilen her bildirim zil geçmişine de düşer."""
        if any(y.metin == b.metin and b.zaman - y.zaman < 120 for y in self._yerel):
            return
        self._yerel.append(b)
        self._yerel = self._yerel[-50:]
        self._birlestir()

    def _birlestir(self):
        feed_olay = {(x.tur, x.olay_no) for x in self._feed if x.olay_no}
        ek = [y for y in self._yerel if not (y.olay_no and (y.tur, y.olay_no) in feed_olay)]
        self._liste = sorted(self._feed + ek, key=lambda x: -x.zaman)[:50]
        self.okunmamis.emit(self._okunmamis_say())
        if self._acik:
            self._doldur()

    def _geldi(self, liste):
        self._yukleniyor = False
        self._feed = list(liste)
        self._birlestir()

    def _okunmamis_say(self):
        return sum(1 for b in self._liste if b.zaman > self._son_okunan)

    def _okundu_isaretle(self):
        if self._liste:
            self._son_okunan = max(self._son_okunan, max(b.zaman for b in self._liste))
            self._ayar.setValue("bildirim/son_okunan", self._son_okunan)
            self.okunmamis.emit(0)

    def hepsini_okundu_yap(self):
        self._okundu_isaretle()
        self._doldur(korunan=True)

    def _doldur(self, korunan=False):
        temizle(self.il)
        if not self._liste:
            self.il.addWidget(BosDurum("bell", "Bildirim yok.", ""))
            self.il.addStretch()
            return
        onceki_gun = None
        bugun = datetime.now().date()
        for b in self._liste:
            gun = datetime.fromtimestamp(b.zaman).date()
            if gun != onceki_gun:
                onceki_gun = gun
                ad = "Bugün" if gun == bugun else ("Dün" if (bugun - gun).days == 1 else gun.strftime("%d.%m.%Y"))
                l = QLabel(ad.upper())
                l.setStyleSheet(f"{T.tip_qss('mikro')} color:{T.YAZI3}; background:transparent; padding:10px 8px 4px 8px;")
                self.il.addWidget(l)
            s = _BildirimSatiri(b, b.zaman > self._son_okunan and not korunan)
            s.tiklandi.connect(self._tikla)
            self.il.addWidget(s)
        self.il.addStretch()

    def _tikla(self, b):
        self.kapat()
        ham = b.ham or {}
        if b.tur in ("olay", "olay_guncelle") and b.olay_no:
            tarih = ham.get("tarih") or D.sv.bugun()
            self.olayAcIstegi.emit(tarih, int(b.olay_no))
        elif b.tur in ("adres_degisti", "webhook_kapali", "sessizlik"):
            self.gezinIstegi.emit("ayarlar", {"bolum": "tunel"})
        elif b.tur == "baglanti":
            self.gezinIstegi.emit("ayarlar", {"bolum": "ag"})
        elif b.tur == "klip_bulundu":
            self.klipIstegi.emit(dict(ham))
        elif b.tur in ("kesit_hazir", "kesit_basarisiz") and b.olay_no:
            self.olayAcIstegi.emit(ham.get("tarih") or D.sv.bugun(), int(b.olay_no))
        elif b.tur == "kesit_duraklatildi":
            self.gezinIstegi.emit("olaylar", {})


# --------------------------------------------------------------------------- pencere.py'nin kullandığı birleşik sınıf
class BildirimMerkezi(QObject):
    """pencere.py sözleşmesi: BildirimMerkezi(depo, pencere); `toast(tur, baslik, metin, eylemler)`, `cekmeceyi_ac()`,
    sinyal `okunmamis_degisti(int)`. Yeni olay akışını (depo.yeni_olay) toast'a çevirir; klip eşleştirmeyi başlatır."""
    okunmamis_degisti = Signal(int)

    def __init__(self, depo, pencere):
        super().__init__(pencere)
        self.depo, self.pencere = depo, pencere
        self.toasts = ToastYoneticisi(pencere)
        self.cekmece = BildirimCekmecesi(pencere)
        self.cekmece.okunmamis.connect(self.okunmamis_degisti)
        self.cekmece.acildi.connect(lambda: self.toasts.gizle(True))
        self.cekmece.kapandi.connect(lambda: self.toasts.gizle(False))
        self.cekmece.olayAcIstegi.connect(lambda t, n: pencere.gezin("olay_detay", tarih=t, no=n))
        self.cekmece.gezinIstegi.connect(lambda h, p: pencere.gezin(h, **p))
        self.toasts.detayIstegi.connect(lambda o: pencere.gezin("olay_detay", olay=o))
        self.toasts.kickIstegi.connect(self._kick_ac)
        if depo is not None:
            depo.bildirimler_degisti.connect(self.cekmece._geldi_disaridan)
            depo.yeni_olay.connect(self._yeni_olay)
            if getattr(depo, "bildirimler", None):
                self.cekmece._geldi_disaridan(depo.bildirimler)
        from arayuz.ekranlar.klip_eslestir import KlipEslestirYoneticisi
        self.klip = KlipEslestirYoneticisi(pencere, self.toasts)
        self.klip.detayIstegi.connect(lambda t, n: pencere.gezin("olay_detay", tarih=t, no=n))
        self.klip.bildirimIstegi.connect(lambda m: self.toast("bilgi", "Yeni klip indi", m))
        QTimer.singleShot(2000, self.klip.baslat)
        pencere.installEventFilter(self)
        self._kesit_hazirlar: list = []          # son 20 sn'deki "hazır" bildirimleri (toplu toast için)
        self._kesit_basarisizlar: list = []
        kd = getattr(pencere, "kesit", None)
        if kd is not None and hasattr(kd, "bildirim"):
            kd.bildirim.connect(self.kesit_bildirimi)
            self._kd_son_motor = None
            kd.motor_degisti.connect(self._motor_degisti)

    def eventFilter(self, o, e):
        if o is self.pencere and e.type() == QEvent.WindowActivate:
            self.klip.odak_degisti()
        return False

    def toast(self, tur, baslik, metin="", eylemler=None):
        """F1/pencere çağrısı. Tek metin verilirse (metin boş) baslik gövde olarak gösterilir."""
        self._kayda_ekle(tur, baslik, metin)
        if metin:
            return self.toasts.goster(tur, metin, eylemler, baslik=baslik)
        return self.toasts.goster(tur, baslik, eylemler)

    def _kayda_ekle(self, tur, baslik, metin, olay=None):
        import time as _t
        tur_s = {"an": "olay", "uyari": "uyari", "hata": "uyari"}.get(tur, "uyari")
        if tur not in ("an", "uyari", "hata", "basari", "bilgi"):
            return
        m = f"{baslik} — {metin}" if metin else baslik
        try:
            b = D.sv.Bildirim(_t.time(), tur_s, m, getattr(olay, "no", None), {"tarih": getattr(olay, "tarih", None)} if olay else {})
            self.cekmece.yerel_ekle(b)
        except Exception:       # noqa
            pass

    def cekmeceyi_ac(self):
        self.cekmece.degistir()

    # ------------------------------------------------------------ otomatik kesit (tasarım §16.7)
    def _zile_ekle(self, tur, metin, no=None, tarih=None):
        import time as _t
        try:
            self.cekmece.yerel_ekle(D.sv.Bildirim(_t.time(), tur, metin, no, {"tarih": tarih} if tarih else {}))
        except Exception:       # noqa
            pass

    def _kesit_ayar_acik(self) -> bool:
        try:
            return bool(D.ayarlari_oku().bildirim.get("kesit_hazir", True))
        except Exception:       # noqa
            return True

    def kesit_bildirimi(self, b: dict):
        """KesitDeposu.bildirim: {tur: kesit_hazir|kesit_basarisiz|motor_degisti|..., tarih, no, yayinci, ...}."""
        import time as _t
        tur = b.get("tur", "")
        tarih, no = b.get("tarih") or D.sv.bugun(), int(b.get("no") or 0)
        ad = B.gosterim_adi(b.get("yayinci", "")) if b.get("yayinci") else ""
        if tur == "kesit_hazir":
            self._kesit_hazirlar = [x for x in self._kesit_hazirlar if _t.time() - x[0] < 20] + [(_t.time(), no)]
            alt = bool(b.get("alt_kalite"))
            kalite = b.get("kalite") or ""
            if alt:
                baslik, metin, ton = f"#{no:03d} hazır — alt kalite ({kalite or '720p'})", "En yüksek kalite alınamadı.", "uyari"
            elif b.get("taslak", True):
                baslik = f"#{no:03d} hazır — taslak hazır"
                parcalar = [ad, B.kat(b["puan"]) if b.get("puan") else "", kalite,
                            f"{b['boyut_bayt'] / 1e6:.0f} MB" if b.get("boyut_bayt") else ""]
                metin, ton = " · ".join(p for p in parcalar if p), "basari"
            else:
                baslik, metin, ton = f"#{no:03d} hazır — kesit hazır", "Taslak üretilemedi, kesit kullanılabilir.", "basari"
            self._zile_ekle("kesit_hazir", f"{baslik} — {metin}" if metin else baslik, no, tarih)
            if not self._kesit_ayar_acik():
                return
            sekme = "kesit" if (alt or not b.get("taslak", True)) else "taslak"
            gez = lambda: self.pencere.gezin("olay_detay", tarih=tarih, no=no, sekme=sekme)
            if len(self._kesit_hazirlar) >= 3:
                for t in list(self.toasts.liste):
                    if t.tur == "basari" and "hazır" in getattr(t, "baslik_metni", ""):
                        self.toasts._kaldir(t)
                nolar = ", ".join(f"#{n:03d}" for _, n in self._kesit_hazirlar[-5:])
                self.toasts.goster("basari", nolar, baslik=f"{len(self._kesit_hazirlar)} kesit hazır",
                                   tikla=lambda: self.pencere.gezin("olaylar", kesit="hazir"))
            else:
                ey = [("Yeniden al", lambda: self._kesit_yeniden(tarih, no))] if alt else [("Aç", gez)]
                t = self.toasts.goster(ton, metin, ey, baslik=baslik, tikla=gez)
                t.baslik_metni = baslik
        elif tur == "kesit_basarisiz":
            self._kesit_basarisizlar = [x for x in self._kesit_basarisizlar if _t.time() - x[0] < 60] + [(_t.time(), no)]
            neden = b.get("hata_kisa") or "Beklenmeyen hata"
            self._zile_ekle("kesit_basarisiz", f"Kesit alınamadı: {neden} — #{no:03d} · {ad}".rstrip(" ·"), no, tarih)
            if len(self._kesit_basarisizlar) >= 3:
                self.toasts.goster("hata", "Olaylar sayfasından tek tek tekrar dene.", baslik=f"{len(self._kesit_basarisizlar)} kesit alınamadı",
                                   tikla=lambda: self.pencere.gezin("olaylar", kesit="basarisiz"))
            else:
                self.toasts.goster("hata", f"#{no:03d} · {ad}".rstrip(" ·"),
                                   [("Tekrar Dene", lambda: self._kesit_yeniden(tarih, no, tekrar=True)),
                                    ("Detay", lambda: self.pencere.gezin("olay_detay", tarih=tarih, no=no))],
                                   baslik=f"Kesit alınamadı: {neden}")

    def _kesit_yeniden(self, tarih, no, tekrar=False):
        from arayuz import kesit_depo as KD
        o = self.depo.olay_bul(tarih, no) if self.depo is not None else None
        if o is None:
            self.toast("uyari", "Olay bulunamadı", f"#{no:03d} numaralı olay okunamadı.")
            return
        D.arka(lambda: KD.kesit_al(o, yeniden=not tekrar),
               ok=lambda r: self.toast("bilgi", f"#{no:03d} kuyruğa eklendi.") if r.get("eklendi") else
               self.toast("uyari", "Kuyruğa eklendi", "Otomatik kesit şu an beklemede; açılınca sırası gelir."),
               hata=lambda e: self.toast("hata", "Kesit alınamadı", D.hata_metni(e)))

    def _motor_degisti(self):
        """Motor durumundan kendiliğinden toast + zil kaydı (yalnız geçişlerde)."""
        import time as _t
        m = self.pencere.kesit.motor
        onceki, self._kd_son_motor = self._kd_son_motor, (m.durum, m.neden)
        if onceki is None or onceki == self._kd_son_motor:
            return
        if m.durum == "duraklatildi" and m.neden != "kullanici":
            metin = m.neden_metni or "Kick 3 kez engelledi."
            self._zile_ekle("kesit_duraklatildi", f"Otomatik kesit duraklatıldı — {metin} Chat dinleme etkilenmedi.")
            self.toasts.goster("hata", f"{metin} Chat dinleme etkilenmedi.",
                               [("Devam Et", lambda: D.arka(self._devam)), ("Ayrıntı", lambda: self.pencere.gezin("olaylar"))],
                               baslik="Otomatik kesit duraklatıldı", anahtar="motor")
        elif m.durum == "bekliyor_engel":
            bitis = _t.strftime("%H:%M", _t.localtime(m.engel_bitis)) if m.engel_bitis else ""
            dk = max(1, int((m.engel_bitis - _t.time()) / 60 + .99)) if m.engel_bitis else 30      # üst çubuk ve kartla aynı hesap
            self.toasts.goster("uyari", f"{dk} dk sonra ({bitis}) tekrar denenecek." if bitis else f"{dk} dk sonra tekrar denenecek.",
                               baslik="Kick kesit indirmeyi engelledi", anahtar="motor")
        elif onceki[0] in ("duraklatildi", "bekliyor_engel") and m.durum in ("calisiyor", "iniyor"):
            n = m.bekleyen_sayi
            self.toasts.goster("bilgi", f"Kuyrukta {n} kesit var." if n else "Yeni olaylar kendiliğinden iner.", baslik="Otomatik kesit devam ediyor", anahtar="motor")

    @staticmethod
    def _devam():
        from arayuz import kesit_depo as KD
        return KD.motor_devam()

    def _kick_ac(self, olay):
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(D.kick_baglanti(olay).url))
        except Exception:       # noqa
            self.toast("hata", "Kick açılamadı", "Tarayıcıdan kick.com'a kendin git.")

    def _yeni_olay(self, b):
        """depo.yeni_olay: servis.Bildirim (tur=olay)."""
        ham = b.ham or {}
        tarih = ham.get("tarih") or D.sv.bugun()
        o = self.depo.olay_bul(tarih, b.olay_no) if hasattr(self.depo, "olay_bul") and b.olay_no else None
        if o is not None:
            self.toasts.yeni_an(o)
            self._kayda_ekle("an", f"Yeni an yakalandı · {B.gosterim_adi(o.yayinci)}", f"{B.kat(o.puan)} · {o.saat}", o)
        else:
            self.toasts.goster("an", b.metin, baslik="Yeni an yakalandı")
