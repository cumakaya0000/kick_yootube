"""Olay listesi bileşenleri (tasarım §6): OlayTablosu (+TabloBasligi), OlayKarti, OlaySatiri (kompakt), MiniHiz,
FiltreCubugu, FiltreDurumu. bilesenler2.py'nin devamıdır (Olaylar ekranı ve F1 'Bu yayıncının anları' kullanır)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import time

from PySide6.QtCore import QDate, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFontMetrics, QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractScrollArea, QDateEdit, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout,
                               QWidget, QWidgetAction)

from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (AkisDuzeni, Cip, DiyalogTaban, Dugme, KisaEtiket, avatar_pixmap, dugme_kilitle,
                                      etiket, ikon_dugme, metin_temiz, temizle)
from arayuz.ortak.ikon import ikon, piksel
from arayuz.ortak import kesit as K

SATIR_IKI, SATIR_TEK = 84, 56
PAD, ARA = 16, 8
NO_W, SAAT_W, PUAN_W, VOD_W, DOS_W, ETIKET_W, EYLEM_W = 64, 88, 80, 80, 108, 150, 124
SEC_W, KESIT_W = 40, 168
DEGER_W = 58                                  # v3: video değeri rozeti sütunu
KLIP_W, PENCERE_W = 72, 112
YAYINCI_MIN, ENCOK_MIN = 140, 200
TEK_MIN, GENIS_MIN = 1440, 1660

DOSYA_SLOTLARI = [("pdf", "file-text", "PDF raporları", ("chat_tam.pdf", "en_cok_yazilanlar.pdf")),
                  ("yorum", "images", "Yorum görselleri", ("yorumlar",)),
                  ("taslak", "film", "Taslak video", ("taslak.mp4",)),
                  ("meta", "file-json", "Olay bilgisi", ("meta.json",))]


def dosya_slot_durumu(dosyalar: dict, slot) -> str:
    """dosyalar {ad: durum(var|yok|uretiliyor|hata)} -> hazir|uretiliyor|hata|bekleniyor|beklemede|yok"""
    ad, ik, aciklama, kal = slot
    d = [dosyalar.get(k, "yok") for k in kal]
    if "hata" in d:
        return "hata"
    if all(x == "var" for x in d):
        return "hazir"
    if "uretiliyor" in d:
        return "uretiliyor"
    if ad == "kesit":
        return "bekleniyor"
    if ad == "taslak" and dosyalar.get("kesit.mp4", "yok") != "var":
        return "beklemede"
    return "yok"


_SLOT_STIL = {"hazir": (None, T.CANLI, "Hazır"), "uretiliyor": ("loader-2", T.BILGI, "Hazırlanıyor…"),
              "bekleniyor": ("hourglass", T.BILGI, "Kesit bekleniyor"), "beklemede": ("hourglass", T.YAZI3, "Kesit eklenince hazırlanır"),
              "hata": ("x-circle", T.HATA_CERCEVE, "Üretilemedi"), "yok": ("alert-circle", T.UYARI, "Dosya bulunamadı")}


def slot_ikon_renk(slot, durum):
    ik_ad = _SLOT_STIL[durum][0] or slot[1]
    return ik_ad, _SLOT_STIL[durum][1], f"{slot[2]}: {_SLOT_STIL[durum][2]}"


def etiket_metni(o) -> str:
    return "Gerçek ✓" if o.etiket == "gercek" else (("Sahte: " + o.sebep) if o.sebep else "Sahte") if o.etiket == "sahte" else ""


def _puan_sari(p) -> bool:
    return p >= 10


def _bos_kesit(o):
    from arayuz.kesit_depo import KesitDurumu
    return KesitDurumu(tarih=o.tarih, no=o.no, durum="yok")


def olay_no(o) -> str:
    return f"#{o.no:03d}"


# --------------------------------------------------------------------------- MiniHiz
class MiniHiz(QWidget):
    """Hafif çizgi/alan grafiği (kart içi). sayilar: kova başına mesaj; olay_kova: olay anı indeksi; pencere=(bas,son) kova."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._s: list = []
        self._ok: int | None = None
        self._pen: tuple | None = None
        self.setMinimumHeight(56)

    def ata(self, sayilar, olay_kova=None, pencere=None):
        self._s, self._ok, self._pen = list(sayilar or []), olay_kova, pencere
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        n = len(self._s)
        if n < 2:
            return
        mx = max(max(self._s), 1)
        pad = 3
        xs = lambda i: pad + (w - 2 * pad) * i / (n - 1)          # noqa
        ys = lambda v: h - pad - (h - 2 * pad) * v / mx          # noqa
        if self._pen:
            a, b = self._pen
            p.fillRect(QRectF(xs(max(0, a)), 0, max(2, xs(min(n - 1, b)) - xs(max(0, a))), h), T.renk_a(T.MARKA, .12))
        yol = QPainterPath()
        yol.moveTo(xs(0), h - pad)
        for i, v in enumerate(self._s):
            yol.lineTo(xs(i), ys(v))
        yol.lineTo(xs(n - 1), h - pad)
        yol.closeSubpath()
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, T.renk_a(T.SARI, .35))
        g.setColorAt(1, T.renk_a(T.SARI, .03))
        p.fillPath(yol, g)
        cizgi = QPainterPath()
        cizgi.moveTo(xs(0), ys(self._s[0]))
        for i, v in enumerate(self._s[1:], 1):
            cizgi.lineTo(xs(i), ys(v))
        p.setPen(QPen(QColor(T.SARI), 1.5))
        p.drawPath(cizgi)
        if self._ok is not None and 0 <= self._ok < n:
            p.setPen(QPen(QColor(T.MARKA), 1.5))
            p.drawLine(QPointF(xs(self._ok), 0), QPointF(xs(self._ok), h))


# --------------------------------------------------------------------------- OlayTablosu
class TabloBasligi(QWidget):
    """Sütun başlıkları: tabloyla aynı yerleşimi kullanır; tıklanabilir sütunlar sıralama ister."""
    siralamaIstegi = Signal(str)

    def __init__(self, tablo):
        super().__init__()
        self.tablo = tablo
        self.sag_bosluk = 0
        self.setFixedHeight(36)
        self.setMouseTracking(True)
        self._hover = None

    def _basliklar(self):
        t = self.tablo
        k, mod = t.kolonlar(self.width() - self.sag_bosluk)
        liste = [("sec", "", Qt.AlignLeft), ("deger", "Puan", Qt.AlignLeft), ("no", "No", Qt.AlignLeft), ("kapak", "", Qt.AlignLeft), ("yayinci", "Yayıncı", Qt.AlignLeft),
                 ("saat", "Saat", Qt.AlignLeft), ("puan", "Güç", Qt.AlignRight)]
        if "vod" in k:
            liste.append(("vod", "VOD", Qt.AlignLeft))
        if "encok" in k:
            liste.append(("encok", "En çok yazılanlar", Qt.AlignLeft))
        if "klip" in k:
            liste += [("klip", "Klip", Qt.AlignLeft), ("pencere", "Pencere", Qt.AlignLeft)]
        liste.append(("kesit", "Kesit", Qt.AlignLeft))
        if "dosya" in k:
            liste.append(("dosya", "Dosyalar", Qt.AlignLeft))
        liste += [("etiket", "Etiket", Qt.AlignLeft)]
        return k, liste

    _SIRALI = {"no": "no", "yayinci": "yayinci", "saat": "saat", "puan": "puan", "deger": "deger"}

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k, liste = self._basliklar()
        f = T.tip("mikro")
        p.setFont(f)
        sira = self.tablo.siralama
        for ad, metin, hiza in liste:
            x, w = k[ad]
            if ad == "sec":
                self.tablo.onay_ciz(p, QRectF(x, (self.height() - 20) / 2, 20, 20), self.tablo.secim_durumu(), self._hover == "sec")
                continue
            aktif = self._SIRALI.get(ad) and ((ad == "deger" and sira == "deger") or (ad == "saat" and sira in ("yeni", "eski")) or
                                              (ad == "puan" and sira in ("puan_cok", "puan_az")) or
                                              (ad == "yayinci" and sira == "yayinci"))
            p.setPen(QColor(T.YAZI if self._hover == ad else (T.SARI if aktif else T.YAZI3)))
            rr = QRect(int(x), 0, int(w) - (14 if ad == "puan" else 0), self.height())
            yazi = metin.upper()
            if aktif:
                ok = "↓" if sira in ("yeni", "puan_cok", "deger") else ("↑" if sira in ("eski", "puan_az") else "A")
                yazi += " " + ok
            fm = QFontMetrics(f)
            p.drawText(rr, Qt.AlignVCenter | hiza, fm.elidedText(yazi, Qt.ElideRight, int(w)))
        p.setPen(QPen(QColor(T.CIZGI), 1))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def _kolon_at(self, x):
        k, liste = self._basliklar()
        for ad, _, _ in liste:
            cx, w = k[ad]
            if cx <= x <= cx + w:
                return ad
        return None

    def mouseMoveEvent(self, e):
        a = self._kolon_at(e.position().x())
        a = a if (a in self._SIRALI or a == "sec") else None
        if a != self._hover:
            self._hover = a
            self.setCursor(Qt.PointingHandCursor if a else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        a = self._kolon_at(e.position().x())
        if a == "sec":
            self.tablo.secim_hepsi_degistir()
            return
        if a in self._SIRALI:
            sira = self.tablo.siralama
            yeni = {"no": "eski" if sira == "yeni" else "yeni", "saat": "eski" if sira == "yeni" else "yeni",
                    "puan": "puan_az" if sira == "puan_cok" else "puan_cok", "yayinci": "yayinci", "deger": "deger"}[a]
            self.siralamaIstegi.emit(yeni)


class OlayTablosu(QAbstractScrollArea):
    """Tüm sütunları kesilmeden gösteren, elle çizilen olay tablosu (§6.3). Sağ eylem sütunu sabit genişlik ve sağa yapışık."""
    olayAcildi = Signal(object)
    etiketIstegi = Signal(object, str)       # olay, "gercek"|"sahte"
    menuIstegi = Signal(object, QPoint)      # etiket rozeti / ⋯
    kickIstegi = Signal(object)
    klasorIstegi = Signal(object)
    siralamaDegisti = Signal(str)
    seciliDegisti = Signal(object)
    secimDegisti = Signal()                  # çoklu seçim (onay kutuları) değişti
    kesitEylem = Signal(object, str)         # olay, "tekrar"|"al"
    kesitAlIstegi = Signal()                 # D kısayolu

    def __init__(self, parent=None):
        super().__init__(parent)
        self.olaylar: list = []
        self.kesitler: dict = {}
        self.motor = None
        self.secimli: set = set()
        self._son_sec = -1
        self._don = False
        self.dosyalar: dict = {}
        self.degerler: dict = {}        # olay_id -> {video_puani, videoluk, gerekce, saniye, degerlendirildi}
        self.vurgu: dict = {}           # olay_id -> bitiş zamanı (3 sn sarı)
        self.siralama = "yeni"
        self.arama = ""
        self.bugun = ""
        self.secili = -1
        self._hover = (-1, None)
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self.verticalScrollBar().setSingleStep(24)
        self._fm = {n: QFontMetrics(T.tip(n)) for n in ("mono", "kucuk", "govde", "govde_k", "mikro")}
        self._zaman = QTimer(self)
        self._zaman.setInterval(60)
        self._zaman.timeout.connect(self._vurgu_tik)
        self._kapak_t = QTimer(self)
        self._kapak_t.setSingleShot(True)
        self._kapak_t.setInterval(400)
        self._kapak_t.timeout.connect(self._kapak_onizle)
        self.setStyleSheet("QAbstractScrollArea { background:transparent; border:none; }")

    # ---- veri
    def ata(self, olaylar, dosyalar=None):
        sec_id = self.olaylar[self.secili].olay_id if 0 <= self.secili < len(self.olaylar) else None
        self.olaylar = list(olaylar)
        if dosyalar is not None:
            self.dosyalar = dosyalar
        self.secili = next((i for i, o in enumerate(self.olaylar) if o.olay_id == sec_id), -1)
        ids = {o.olay_id for o in self.olaylar}
        if not self.secimli <= ids:
            self.secimli &= ids
            self.secimDegisti.emit()
        self._aralik()
        self.viewport().update()

    def degerleri_ata(self, d: dict):
        self.degerler = d or {}
        self.viewport().update()

    def dosyalari_ata(self, d):
        self.dosyalar = d
        self.viewport().update()

    def kesitleri_ata(self, durumlar: dict, motor=None):
        self.kesitler, self.motor = durumlar, motor
        don = any(durumlar.get(o.olay_id) is not None and durumlar[o.olay_id].durum in ("iniyor", "isleniyor", "kuyrukta") for o in self.olaylar[:80])
        if don != self._don:
            self._don = don
            (K.donus().ekle if don else K.donus().cikar)(self.viewport())
        self.viewport().update()

    def _kd(self, o):
        return self.kesitler.get(o.olay_id) or _bos_kesit(o)

    # ---- çoklu seçim
    def secim_say(self):
        return len(self.secimli)

    def secim_durumu(self) -> int:
        if not self.secimli or not self.olaylar:
            return 0
        n = sum(1 for o in self.olaylar if o.olay_id in self.secimli)
        return 1 if n == len(self.olaylar) else 2

    def secili_olaylar(self):
        return [o for o in self.olaylar if o.olay_id in self.secimli]

    def secim_hepsi(self, b=True):
        self.secimli = {o.olay_id for o in self.olaylar} if b else set()
        self.viewport().update()
        self.secimDegisti.emit()

    def secim_hepsi_degistir(self):
        self.secim_hepsi(self.secim_durumu() != 1)

    def secim_temizle(self):
        if self.secimli:
            self.secim_hepsi(False)

    def secim_kume_ata(self, idler):
        self.secimli = set(idler)
        self.viewport().update()
        self.secimDegisti.emit()

    def _sec_degistir(self, i, aralik=False):
        o = self.olaylar[i]
        if aralik and self._son_sec >= 0:
            a, b = sorted((self._son_sec, i))
            hedef = o.olay_id not in self.secimli
            for x in self.olaylar[a:b + 1]:
                (self.secimli.add if hedef else self.secimli.discard)(x.olay_id)
        else:
            (self.secimli.discard if o.olay_id in self.secimli else self.secimli.add)(o.olay_id)
        self._son_sec = i
        self.viewport().update()
        self.secimDegisti.emit()

    @staticmethod
    def onay_ciz(p, r: QRectF, durum: int, hover=False):
        """20 px onay kutusu: durum 0 boş, 1 seçili, 2 kısmi."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        dolu = durum > 0
        p.setPen(QPen(QColor(T.MARKA_DUGME if dolu else (T.YAZI3 if hover else T.CIZGI_GUCLU)), 1.5))
        p.setBrush(QColor(T.MARKA_DUGME) if dolu else Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 5, 5)
        if durum == 1:
            p.drawPixmap(QPointF(r.x() + 3, r.y() + 3), piksel("check", 14, "#FFFFFF"))
        elif durum == 2:
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.drawLine(QPointF(r.x() + 6, r.center().y()), QPointF(r.right() - 6, r.center().y()))
        p.restore()

    def vurgula(self, olay_id, sn=3.0):
        self.vurgu[olay_id] = time.monotonic() + sn
        if not self._zaman.isActive():
            self._zaman.start()
        self.viewport().update()

    def _vurgu_tik(self):
        simdi = time.monotonic()
        self.vurgu = {k: v for k, v in self.vurgu.items() if v > simdi}
        if not self.vurgu:
            self._zaman.stop()
        self.viewport().update()

    def satir_h(self):
        return SATIR_TEK if self.viewport().width() >= TEK_MIN else SATIR_IKI

    def _aralik(self):
        h = self.satir_h()
        vp = self.viewport().height()
        self.verticalScrollBar().setRange(0, max(0, len(self.olaylar) * h - vp))
        self.verticalScrollBar().setPageStep(vp)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._aralik()

    # ---- yerleşim
    def kolonlar(self, W):
        """{ad: (x, w)}, mod ('tek'|'iki'). W: kullanılabilir genişlik. 'iki' kipte VOD, en çok yazılanlar ve dosyalar ikincil satırdadır."""
        tek = W >= TEK_MIN
        genis = W >= GENIS_MIN
        sag = W - PAD
        k = {}
        k["eylem"] = (sag - EYLEM_W, EYLEM_W)
        sag -= EYLEM_W + ARA
        k["etiket"] = (sag - ETIKET_W, ETIKET_W)
        sag -= ETIKET_W + ARA
        if tek:
            k["dosya"] = (sag - DOS_W, DOS_W)
            sag -= DOS_W + ARA
        if genis:
            k["pencere"] = (sag - PENCERE_W, PENCERE_W)
            sag -= PENCERE_W + ARA
            k["klip"] = (sag - KLIP_W, KLIP_W)
            sag -= KLIP_W + ARA
        kesit_w = KESIT_W if tek else 140          # iki satırlı kipte (1280-1440) yer dar: kesit sütunu daralır, Güç sütunu Kesit'in üstüne binmez
        k["kesit"] = (sag - kesit_w, kesit_w)
        sag -= kesit_w + ARA
        x = PAD
        k["sec"] = (x, SEC_W)
        x += SEC_W + ARA
        k["deger"] = (x, DEGER_W)
        x += DEGER_W + ARA
        k["no"] = (x, NO_W)
        x += NO_W + ARA
        kw = 44 if tek else 52
        k["kapak"] = (x, kw)
        x += kw + ARA
        if tek:
            bos = sag - x - (SAAT_W + PUAN_W + VOD_W + 3 * ARA) - ARA
            yay = YAYINCI_MIN + max(0, min(80, int((bos - YAYINCI_MIN - ENCOK_MIN) * 0.3)))
        else:
            yay = max(88, sag - x - SAAT_W - PUAN_W - 2 * ARA)
        k["yayinci"] = (x, yay)
        x += yay + ARA
        k["saat"] = (x, SAAT_W)
        x += SAAT_W + ARA
        k["puan"] = (x, PUAN_W)
        x += PUAN_W + ARA
        if tek:
            k["vod"] = (x, VOD_W)
            x += VOD_W + ARA
            k["encok"] = (x, max(ENCOK_MIN, sag - x))
        return k, ("tek" if tek else "iki")

    def _parcalar(self, i, o, W, h):
        """Bir satırdaki tıklanabilir/ipucu alanları: {ad: (QRectF, ipucu)}."""
        k, mod = self.kolonlar(W)
        y = i * h - self.verticalScrollBar().value()
        P = {}
        ey = y + (h - 36) / 2
        ex = k["eylem"][0]
        P["kick"] = (QRectF(ex, ey, 36, 36), "Kick'te aç")
        P["klasor"] = (QRectF(ex + 40, ey, 36, 36), "Klasörü aç")
        P["daha"] = (QRectF(ex + 80, ey, 36, 36), "Diğer işlemler")
        ex2, ew = k["etiket"]
        if o.etiket is None:
            P["gercek"] = (QRectF(ex2, y + (h - 32) / 2, 32, 32), "Gerçek olarak işaretle (G)")
            P["sahte"] = (QRectF(ex2 + 40, y + (h - 32) / 2, 32, 32), "Sahte olarak işaretle (S)")
        else:
            tip = etiket_metni(o)
            P["rozet"] = (QRectF(ex2, y + (h - 28) / 2, ew, 28), (o.sebep and f"Sahte: {o.sebep}") or "Etiketi değiştir")
        if "dosya" in k:
            dx = k["dosya"][0]
            d = self.dosyalar.get(o.olay_id, {})
            for n, slot in enumerate(DOSYA_SLOTLARI):
                _, _, ip = slot_ikon_renk(slot, dosya_slot_durumu(d, slot))
                P[f"dosya{n}"] = (QRectF(dx + n * 24, y + (h - 20) / 2, 20, 20), ip)
        sx, _ = k["sec"]
        P["sec"] = (QRectF(sx, y + (h - 20) / 2, 20, 20), "Seç")
        dx_, _ = k["deger"]
        P["deger"] = (QRectF(dx_, (y + h / 2 - 14) if mod == "tek" else (y + 22), 28, 28), self._deger_ipucu(o))
        kx, kw_ = k["kapak"]
        kh = self.kapak_olcu(mod)
        P["kapak"] = (QRectF(kx + (kw_ - kh[0]) / 2, y + (h - kh[1]) / 2 if mod == "tek" else y + 4, kh[0], kh[1]), "")
        d_ = self._kd(o)
        st = K.cip_stili(d_, self.motor, o.yayinci)
        cx, cw = k["kesit"]
        cy0 = (y + h / 2 - 20) if mod == "tek" else (y + 16)
        pw = K.pilula_olcu(st)
        P["kesit"] = (QRectF(cx, cy0, pw, 24), st.ipucu)
        if st.eylem:
            P["kesit_eylem"] = (QRectF(cx + pw + 4, cy0 - 2, 28, 28), "Tekrar dene" if st.eylem == "tekrar" else "Kesiti şimdi al")
        return P, k, mod

    @staticmethod
    def kapak_olcu(mod):
        return (28, 50) if mod == "tek" else (36, 64)

    def paintEvent(self, e):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        W = self.viewport().width()
        h = self.satir_h()
        kay = self.verticalScrollBar().value()
        ilk = max(0, kay // h)
        son = min(len(self.olaylar), (kay + self.viewport().height()) // h + 2)
        simdi = time.monotonic()
        for i in range(ilk, son):
            o = self.olaylar[i]
            y = i * h - kay
            self._satir_ciz(p, i, o, y, W, h, simdi)

    def _satir_ciz(self, p, i, o, y, W, h, simdi):
        parcalar, k, mod = self._parcalar(i, o, W, h)
        r = QRectF(0, y, W, h)
        kd = self._kd(o)
        secili_coklu = o.olay_id in self.secimli
        if i == self.secili or secili_coklu:
            p.fillRect(r, self._rgba(T.SECILI_RGBA))
        elif self._hover[0] == i:
            p.fillRect(r, QColor(T.HOVER))
        if i == self.secili:
            p.fillRect(QRectF(0, y, 3, h), QColor(T.MARKA))
        if kd.durum == "basarisiz":
            p.fillRect(QRectF(3 if i == self.secili else 0, y, 3, h), QColor(T.HATA_CERCEVE))
        bit = self.vurgu.get(o.olay_id)
        if bit and bit > simdi:
            c = QColor(T.SARI)
            c.setAlphaF(0.22 * min(1.0, (bit - simdi) / 1.5))
            p.fillRect(r, c)
        p.setPen(QPen(QColor(T.CIZGI), 1))
        p.drawLine(QPointF(0, y + h - 0.5), QPointF(W, y + h - 0.5))

        tek = mod == "tek"
        cy1 = y + (h / 2 if tek else 36)
        hucre = (lambda x_, w_: QRectF(x_, y, w_, h)) if tek else (lambda x_, w_: QRectF(x_, cy1 - 12, w_, 24))
        # Seç (yalnız hover ya da herhangi bir seçim varken; işaretliyse hep)
        if secili_coklu or self.secimli or self._hover[0] == i:
            self.onay_ciz(p, parcalar["sec"][0], 1 if secili_coklu else 0, self._hover == (i, "sec"))
        # Video değeri rozeti
        self._deger_ciz(p, parcalar["deger"][0], self.degerler.get(o.olay_id))
        # No
        x, w = k["no"]
        p.setFont(T.tip("mono"))
        p.setPen(QColor(T.YAZI2))
        p.drawText(hucre(x, w), Qt.AlignVCenter | Qt.AlignLeft, olay_no(o))
        # Kapak
        K.kapak_ciz(p, parcalar["kapak"][0], kd, self._hover == (i, "kapak"), K.aci())
        # Yayıncı
        x, w = k["yayinci"]
        p.drawPixmap(QPointF(x, cy1 - 12), avatar_pixmap(o.yayinci, 24))
        ad = B.gosterim_adi(o.yayinci)
        p.setFont(T.tip("govde_k"))
        p.setPen(QColor(T.YAZI))
        fm = self._fm["govde_k"]
        gk = (self.degerler.get(o.olay_id) or {}).get("gerekce") if tek else ""
        if gk:
            p.drawText(QRectF(x + 32, y + 8, w - 32, 22), Qt.AlignVCenter | Qt.AlignLeft, fm.elidedText(ad, Qt.ElideRight, int(w - 32)))
            p.setFont(T.tip("kucuk"))
            p.setPen(QColor(T.YAZI2))
            p.drawText(QRectF(x + 32, y + 29, w - 32, 18), Qt.AlignVCenter | Qt.AlignLeft, self._fm["kucuk"].elidedText(gk, Qt.ElideRight, int(w - 32)))
        else:
            p.drawText(QRectF(x + 32, cy1 - 12, w - 32, 24), Qt.AlignVCenter | Qt.AlignLeft,
                       fm.elidedText(ad, Qt.ElideRight, int(w - 32)))
        # Saat
        x, w = k["saat"]
        p.setFont(T.tip("mono"))
        p.setPen(QColor(T.YAZI))
        if o.tarih != self.bugun and tek:
            p.drawText(QRectF(x, y + h / 2 - 17, w, 18), Qt.AlignVCenter | Qt.AlignLeft, o.saat)
            p.setFont(T.tip("kucuk"))
            p.setPen(QColor(T.YAZI3))
            p.drawText(QRectF(x, y + h / 2 + 1, w, 16), Qt.AlignVCenter | Qt.AlignLeft, self._tarih_kisa(o.tarih))
        else:
            p.drawText(hucre(x, w), Qt.AlignVCenter | Qt.AlignLeft, o.saat)
        # Puan
        x, w = k["puan"]
        buyuk = _puan_sari(o.puan)
        f = T.font(13, 700 if buyuk else 400, mono=True)
        p.setFont(f)
        p.setPen(QColor(T.SARI if buyuk else T.YAZI))
        metin = B.kat(o.puan)
        tw = QFontMetrics(f).horizontalAdvance(metin)
        w -= 14
        p.drawText(hucre(x, w), Qt.AlignVCenter | Qt.AlignRight, metin)
        if buyuk:
            p.drawPixmap(QPointF(x + w - tw - 20, hucre(x, w).center().y() - 8), piksel("flame", 16, T.SARI))
        # VOD / En çok yazılanlar (yalnız 'tek' kipte ana satırda)
        if "vod" in k:
            x, w = k["vod"]
            self._vod_ciz(p, o, hucre(x, w))
        if "encok" in k:
            x, w = k["encok"]
            self._chipler(p, o, x, cy1 - 12, w)
        if mod == "iki":
            self._alt_satir(p, o, k, y + 62, x_bas=k["yayinci"][0], x_son=k["kesit"][0] - ARA)
        # Klip / pencere (geniş)
        if "klip" in k:
            p.setFont(T.tip("mono"))
            p.setPen(QColor(T.YAZI2))
            xk, wk = k["klip"]
            p.drawText(QRectF(xk, y, wk, h), Qt.AlignVCenter | Qt.AlignLeft, B.sayi(o.klip_sayisi))
            xp, wp = k["pencere"]
            p.drawText(QRectF(xp, y, wp, h), Qt.AlignVCenter | Qt.AlignLeft, B.sayi(o.pencere_mesaj))
        # Kesit: çip + eylem + ikinci satır
        st = K.cip_stili(kd, self.motor, o.yayinci)
        pr = parcalar["kesit"][0]
        K.pilula_ciz(p, pr.x(), pr.y(), st, False, K.aci())
        if "kesit_eylem" in parcalar:
            rr = parcalar["kesit_eylem"][0]
            sur = self._hover == (i, "kesit_eylem")
            if sur:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.CIZGI))
                p.drawRoundedRect(rr, T.R_DUGME, T.R_DUGME)
            p.drawPixmap(QPointF(rr.x() + 6, rr.y() + 6), piksel("refresh-cw" if st.eylem == "tekrar" else "download", 16, T.YAZI if sur else T.YAZI2))
        if st.ikinci:
            kx, kw_ = k["kesit"]
            p.setFont(T.tip("kucuk"))
            p.setPen(QColor(T.YAZI2))
            ikinci = self._fm["kucuk"].elidedText(st.ikinci, Qt.ElideRight, int(kw_))
            p.drawText(QRectF(kx, pr.y() + 27, kw_, 16), Qt.AlignVCenter | Qt.AlignLeft, ikinci)
        # Dosyalar
        if "dosya" in k:
            d = self.dosyalar.get(o.olay_id, {})
            for n, slot in enumerate(DOSYA_SLOTLARI):
                ik, renk, _ = slot_ikon_renk(slot, dosya_slot_durumu(d, slot))
                rr = parcalar[f"dosya{n}"][0]
                p.drawPixmap(QPointF(rr.x() + 2, rr.y() + 2), piksel(ik, 16, renk))
        # Etiket
        self._etiket_ciz(p, o, parcalar)
        # Eylemler
        for ad_, ik in (("kick", "external-link"), ("klasor", "folder-open"), ("daha", "ellipsis")):
            rr = parcalar[ad_][0]
            sur = self._hover[0] == i and self._hover[1] == ad_
            if sur:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.CIZGI))
                p.drawRoundedRect(rr, T.R_DUGME, T.R_DUGME)
            p.drawPixmap(QPointF(rr.x() + 9, rr.y() + 9), piksel(ik, 18, T.YAZI if sur else T.YAZI2))

    def _deger_ipucu(self, o):
        d = self.degerler.get(o.olay_id)
        if not d or d.get("video_puani") is None:
            return "Puanlanmadı. Üstteki 'Hepsini puanla' ile video değeri hesaplanır."
        m = f"Video değeri {int(round(d['video_puani']))}" + (" · Videoluk" if d.get("videoluk") else "")
        if d.get("gerekce"):
            m += "\n" + d["gerekce"]
        if d.get("saniye") is not None:
            m += f"\nKesitte {int(d['saniye']) // 60}:{int(d['saniye']) % 60:02d}"
        return m

    @staticmethod
    def _deger_ciz(p, r: QRectF, d):
        """28 px yuvarlak rozet: >=70 sarı dolgu, 50-69 sarı çerçeve, <50 gri çerçeve, puansız kesikli '…' (tasarım v3.0 PuanRozeti)."""
        vp = (d or {}).get("video_puani")
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if vp is None:
            pen = QPen(QColor(T.CIZGI_GUCLU), 1.2, Qt.DashLine)
            p.setPen(pen); p.setBrush(Qt.NoBrush); p.drawEllipse(r.adjusted(1, 1, -1, -1))
            p.setPen(QColor(T.YAZI3)); p.setFont(T.font(12, 600)); p.drawText(r, Qt.AlignCenter, "…")
        else:
            if vp >= 70:
                p.setPen(Qt.NoPen); p.setBrush(QColor(T.SARI)); p.drawEllipse(r.adjusted(1, 1, -1, -1)); yazi = T.YAZI_TERS
            else:
                renk = T.SARI if vp >= 50 else T.CIZGI_GUCLU
                p.setPen(QPen(QColor(renk), 1.5)); p.setBrush(Qt.NoBrush); p.drawEllipse(r.adjusted(1, 1, -1, -1)); yazi = T.SARI if vp >= 50 else T.YAZI2
            p.setPen(QColor(yazi)); p.setFont(T.font(12, 700)); p.drawText(r, Qt.AlignCenter, str(int(round(vp))))
        p.restore()

    @staticmethod
    def _rgba(s):
        a = [x.strip() for x in s[s.index("(") + 1:s.rindex(")")].split(",")]
        return QColor(int(a[0]), int(a[1]), int(a[2]), int(a[3]))

    @staticmethod
    def _tarih_kisa(t):
        try:
            d = datetime.strptime(t, "%Y-%m-%d")
            ay = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"][d.month - 1]
            return f"{d.day} {ay}"
        except ValueError:
            return t

    def _vod_ciz(self, p, o, r):
        if o.vod_zamani:
            p.setFont(T.tip("mono"))
            p.setPen(QColor(T.YAZI))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, o.vod_zamani)
        else:
            p.setFont(T.tip("kucuk"))
            p.setPen(QColor(T.YAZI3))
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, "Bilinmiyor")

    def _chip_olcu(self, o):
        """[(metin, adet, genislik)], hepsi."""
        f = T.font(12, 600)
        fm = QFontMetrics(f)
        fm_m = QFontMetrics(T.font(12, 600, mono=True))
        liste = []
        for e in o.en_cok_yazilanlar:
            m = metin_temiz(e.metin)
            if len(m) > 14:
                m = m[:13] + "…"
            a = f"×{e.adet}"
            liste.append((m, a, 10 + fm.horizontalAdvance(m) + 6 + fm_m.horizontalAdvance(a) + 10))
        return liste

    def _chipler(self, p, o, x, y, w):
        liste = self._chip_olcu(o)
        f, fm_ = T.font(12, 600), T.font(12, 600, mono=True)
        gx, ilk = x, True
        gosterilen = 0
        for i, (m, a, cw) in enumerate(liste[:3]):
            kalan = len(liste) - i - 1
            ek = 40 if kalan > 0 else 0
            if gx + cw + ek > x + w and gosterilen > 0:
                break
            self._chip_ciz(p, gx, y, cw, m, a, f, fm_)
            gx += cw + 6
            gosterilen += 1
        gizli = len(liste) - gosterilen
        if gizli > 0:
            self._chip_ciz(p, gx, y, 34, f"+{gizli}", "", f, fm_)
        if not liste:
            p.setFont(T.tip("kucuk"))
            p.setPen(QColor(T.YAZI3))
            p.drawText(QRectF(x, y, w, 24), Qt.AlignVCenter, "Tekrarlanan mesaj yok")

    def _chip_ciz(self, p, x, y, w, metin, adet, f, fm_):
        zemin = QColor(T.YUKSELTILMIS)
        eslesme = self.arama and self.arama.lower() in metin.lower()
        p.setPen(QPen(QColor(T.SARI if eslesme else T.CIZGI), 1))
        p.setBrush(zemin)
        p.drawRoundedRect(QRectF(x + 0.5, y + 0.5, w - 1, 23), 12, 12)
        p.setFont(f)
        p.setPen(QColor(T.SARI if eslesme else T.YAZI))
        if adet:
            mw = QFontMetrics(f).horizontalAdvance(metin)
            p.drawText(QRectF(x + 10, y, mw + 2, 24), Qt.AlignVCenter, metin)
            p.setFont(fm_)
            p.setPen(QColor(T.YAZI2))
            p.drawText(QRectF(x + 10 + mw + 6, y, w, 24), Qt.AlignVCenter, adet)
        else:
            p.drawText(QRectF(x, y, w, 24), Qt.AlignCenter, metin)

    def _alt_satir(self, p, o, k, y, x_bas, x_son):
        """İki satırlı kipte ikincil bilgi: VOD · en çok yazılanlar · dosya durumları (kesilmez, sığmayan atılır)."""
        x = x_bas
        p.setFont(T.tip("kucuk"))
        fm = self._fm["kucuk"]
        parcalar = []
        if o.tarih != self.bugun:
            parcalar.append(("t", self._tarih_kisa(o.tarih)))
        parcalar.append(("t", f"VOD {o.vod_zamani}" if o.vod_zamani else "VOD bilinmiyor"))
        enc = []
        for e in o.en_cok_yazilanlar[:2]:
            m = metin_temiz(e.metin)
            m = (m[:11] + "…") if len(m) > 12 else m
            enc.append(("t", f"{m} ×{e.adet}"))
        parcalar += enc[:1]
        d = self.dosyalar.get(o.olay_id, {})
        for n, slot in enumerate(DOSYA_SLOTLARI):
            parcalar.append(("i", slot, dosya_slot_durumu(d, slot)))
        parcalar += enc[1:]
        for pr in parcalar:
            if pr[0] == "t":
                tw = fm.horizontalAdvance(pr[1])
                if x + tw > x_son:
                    break
                p.setPen(QColor(T.YAZI2))
                p.drawText(QRectF(x, y, tw + 2, 18), Qt.AlignVCenter, pr[1])
                x += tw + 12
            else:
                slot, durum = pr[1], pr[2]
                ik, renk, _ = slot_ikon_renk(slot, durum)
                kisa = {"pdf": "PDF", "yorum": "yorum", "taslak": "taslak", "meta": "meta"}[slot[0]]
                tw = fm.horizontalAdvance(kisa)
                if x + 14 + 4 + tw > x_son:
                    break
                p.drawPixmap(QPointF(x, y + 2), piksel(ik, 14, renk))
                p.setPen(QColor(T.YAZI2))
                p.drawText(QRectF(x + 18, y, tw + 2, 18), Qt.AlignVCenter, kisa)
                x += 18 + tw + 10

    def _etiket_ciz(self, p, o, parcalar):
        if o.etiket is None:
            for ad_, ik in (("gercek", "thumbs-up"), ("sahte", "thumbs-down")):
                rr = parcalar[ad_][0]
                sur = self._hover[1] == ad_ and self.olaylar[self._hover[0]] is o
                p.setPen(QPen(QColor(T.YAZI3 if sur else T.CIZGI_GUCLU), 1))
                p.setBrush(QColor(T.HOVER) if sur else Qt.NoBrush)
                p.drawRoundedRect(rr.adjusted(0.5, 0.5, -0.5, -0.5), T.R_DUGME, T.R_DUGME)
                p.drawPixmap(QPointF(rr.x() + 8, rr.y() + 8), piksel(ik, 16, T.CANLI if (sur and ad_ == "gercek") else
                                                                     (T.HATA_CERCEVE if sur else T.YAZI2)))
            return
        rr = parcalar["rozet"][0]
        gercek = o.etiket == "gercek"
        metin = "Gerçek" if gercek else ("Sahte: " + (o.sebep[:20] + ("…" if len(o.sebep) > 20 else "")) if o.sebep else "Sahte")
        f = T.font(12, 600)
        fm = QFontMetrics(f)
        ik = piksel("check" if gercek else "x", 14, T.CANLI if gercek else T.HATA_CERCEVE)
        w = min(rr.width(), 10 + 14 + 6 + fm.horizontalAdvance(metin) + 10)
        kutu = QRectF(rr.x(), rr.y(), w, 26).translated(0, 1)
        p.setPen(QPen(QColor(T.CANLI if gercek else T.HATA_CERCEVE).darker(180 if gercek else 120), 1))
        p.setBrush(self._rgba(T.CANLI_SOLUK) if gercek else QColor(T.HATA_ZEMIN))
        p.drawRoundedRect(kutu, 13, 13)
        p.drawPixmap(QPointF(kutu.x() + 9, kutu.y() + 6), ik)
        p.setFont(f)
        p.setPen(QColor(T.CANLI if gercek else T.HATA_YAZI))
        p.drawText(QRectF(kutu.x() + 29, kutu.y(), w - 36, 26), Qt.AlignVCenter, fm.elidedText(metin, Qt.ElideRight, int(w - 36)))

    # ---- fare / klavye
    def _bul(self, pos):
        h = self.satir_h()
        i = (pos.y() + self.verticalScrollBar().value()) // h
        if not (0 <= i < len(self.olaylar)):
            return -1, None, None
        o = self.olaylar[i]
        P, _, _ = self._parcalar(i, o, self.viewport().width(), h)
        for ad, (rr, ip) in P.items():
            if rr.contains(QPointF(pos)):
                return i, ad, ip
        return i, None, None

    def mouseMoveEvent(self, e):
        i, ad, ip = self._bul(e.position().toPoint())
        if (i, ad) != self._hover:
            self._hover = (i, ad)
            self.viewport().setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.viewport().update()
            if ad == "kapak":
                self._kapak_t.start()
            else:
                self._kapak_t.stop()
                K.KapakOnizleme.gizle()
            if ip:
                QToolTip.showText(e.globalPosition().toPoint(), ip, self.viewport())
            elif i >= 0:
                tip = self._satir_ipucu(self.olaylar[i], e.position().toPoint())
                if tip:
                    QToolTip.showText(e.globalPosition().toPoint(), tip, self.viewport())
                else:
                    QToolTip.hideText()
            else:
                QToolTip.hideText()

    def _kapak_onizle(self):
        i, ad = self._hover
        if ad == "kapak" and 0 <= i < len(self.olaylar):
            from PySide6.QtGui import QCursor
            y = K.kapak_yolu(self._kd(self.olaylar[i]))
            if y:
                K.KapakOnizleme.goster(QCursor.pos(), y)

    def _satir_ipucu(self, o, pos):
        k, _ = self.kolonlar(self.viewport().width())
        x = pos.x()
        if "encok" in k:
            sx, sw = k["encok"]
            if sx <= x <= sx + sw and o.en_cok_yazilanlar:
                return "\n".join(f"{metin_temiz(e.metin)}  ×{e.adet}" for e in o.en_cok_yazilanlar)
        elif o.en_cok_yazilanlar and pos.y() % self.satir_h() > 56:
            return "\n".join(f"{metin_temiz(e.metin)}  ×{e.adet}" for e in o.en_cok_yazilanlar)
        kx, kw_ = k["kesit"]
        if kx <= x <= kx + kw_:
            st = K.cip_stili(self._kd(o), self.motor, o.yayinci)
            return (st.ipucu + ("\n" + st.ikinci if st.ikinci else "")).strip()
        yx, yw = k["yayinci"]
        if yx <= x <= yx + yw:
            return B.gosterim_adi(o.yayinci)
        if "vod" in k and k["vod"][0] <= x <= k["vod"][0] + k["vod"][1] and not o.vod_zamani:
            return "Yayın başlangıcı kaydedilmedi."
        px, pw = k["puan"]
        if px <= x <= px + pw:
            return "Chat hızı o yayının normalinin kaç katına çıktı."
        return ""

    def leaveEvent(self, e):
        self._hover = (-1, None)
        self._kapak_t.stop()
        K.KapakOnizleme.gizle()
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        i, ad, _ = self._bul(e.position().toPoint())
        if i < 0:
            return
        o = self.olaylar[i]
        mod = e.modifiers()
        if ad == "sec" or (mod & (Qt.ControlModifier | Qt.ShiftModifier) and ad not in ("kesit_eylem", "gercek", "sahte", "rozet", "daha", "kick", "klasor")):
            self.sec(i)
            self._sec_degistir(i, aralik=bool(mod & Qt.ShiftModifier) or False)
            return
        self.sec(i)
        K.KapakOnizleme.gizle()
        if ad in ("gercek", "sahte"):
            self.etiketIstegi.emit(o, ad)
        elif ad in ("rozet", "daha"):
            self.menuIstegi.emit(o, e.globalPosition().toPoint())
        elif ad == "kick":
            self.kickIstegi.emit(o)
        elif ad == "klasor":
            self.klasorIstegi.emit(o)
        elif ad == "kesit_eylem":
            self.kesitEylem.emit(o, K.cip_stili(self._kd(o), self.motor, o.yayinci).eylem)
        else:
            self.olayAcildi.emit(o)

    def contextMenuEvent(self, e):
        i, _, _ = self._bul(e.pos())
        if i >= 0:
            self.sec(i)
            self.menuIstegi.emit(self.olaylar[i], e.globalPos())

    def sec(self, i):
        if i != self.secili:
            self.secili = i
            self.viewport().update()
            self.seciliDegisti.emit(self.olaylar[i] if 0 <= i < len(self.olaylar) else None)

    def secili_olay(self):
        return self.olaylar[self.secili] if 0 <= self.secili < len(self.olaylar) else None

    def keyPressEvent(self, e: QKeyEvent):
        n = len(self.olaylar)
        k = e.key()
        if not n:
            return super().keyPressEvent(e)
        if k == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            self.secim_hepsi(True)
        elif k == Qt.Key_Space and self.secili_olay():
            self._sec_degistir(self.secili)
        elif k == Qt.Key_D and self.secimli:
            self.kesitAlIstegi.emit()
        elif k == Qt.Key_Down:
            self._git(min(n - 1, self.secili + 1))
        elif k == Qt.Key_Up:
            self._git(max(0, self.secili - 1))
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.secili_olay():
            self.olayAcildi.emit(self.secili_olay())
        elif k == Qt.Key_G and self.secili_olay():
            self.etiketIstegi.emit(self.secili_olay(), "gercek")
        elif k == Qt.Key_S and self.secili_olay() and not (e.modifiers() & Qt.ControlModifier):
            self.etiketIstegi.emit(self.secili_olay(), "sahte")
        elif k == Qt.Key_K and self.secili_olay():
            self.kickIstegi.emit(self.secili_olay())
        elif k == Qt.Key_O and self.secili_olay():
            self.klasorIstegi.emit(self.secili_olay())
        else:
            super().keyPressEvent(e)

    def _git(self, i):
        self.sec(i)
        h = self.satir_h()
        sb = self.verticalScrollBar()
        ust, alt = i * h, (i + 1) * h
        if ust < sb.value():
            sb.setValue(ust)
        elif alt > sb.value() + self.viewport().height():
            sb.setValue(alt - self.viewport().height())

    def focusInEvent(self, e):
        if self.secili < 0 and self.olaylar:
            self.sec(0)
        super().focusInEvent(e)

    def en_uste(self):
        self.verticalScrollBar().setValue(0)


# --------------------------------------------------------------------------- OlaySatiri (kompakt, F1 için)
class OlaySatiri(QFrame):
    """Kompakt olay satırı: #no · saat · puan · en çok yazılan çipleri · etiket. Tıklayınca `tiklandi(olay)`."""
    tiklandi = Signal(object)

    def __init__(self, olay, gosterim_yayinci=False, parent=None):
        super().__init__(parent)
        self.olay = olay
        self.setObjectName("OlaySatiriF2")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(48)
        self.setStyleSheet(f"QFrame#OlaySatiriF2 {{ background:transparent; border-radius:{T.R_GIRIS}px; }}"
                           f"QFrame#OlaySatiriF2:hover {{ background:{T.HOVER}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(12)
        no = QLabel(olay_no(olay))
        no.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2};")
        no.setFixedWidth(max(48, QFontMetrics(T.tip('mono')).horizontalAdvance("#9999") + 6))
        lay.addWidget(no)
        if gosterim_yayinci:
            ad = KisaEtiket(B.gosterim_adi(olay.yayinci))
            ad.setFixedWidth(110)
            lay.addWidget(ad)
        saat = QLabel(olay.saat)
        saat.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI};")
        lay.addWidget(saat)
        pu = QLabel(B.kat(olay.puan))
        buy = _puan_sari(olay.puan)
        pu.setStyleSheet(f"{T.tip_qss('mono')} font-weight:{700 if buy else 400}; color:{T.SARI if buy else T.YAZI};")
        pu.setMinimumWidth(QFontMetrics(T.tip("mono")).horizontalAdvance("999,9x") + 4)
        pu.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(pu)
        cip = QHBoxLayout()
        cip.setSpacing(6)
        for e in olay.en_cok_yazilanlar[:2]:
            m = metin_temiz(e.metin)
            c = Cip(f"{B.kisalt(m, 14)} ×{e.adet}", "notr")
            c.setToolTip(m)
            cip.addWidget(c)
        lay.addLayout(cip)
        lay.addStretch()
        if olay.etiket == "gercek":
            lay.addWidget(Cip("Gerçek", "canli", "check"))
        elif olay.etiket == "sahte":
            lay.addWidget(Cip("Sahte", "hata", "x"))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tiklandi.emit(self.olay)
        super().mouseReleaseEvent(e)


# --------------------------------------------------------------------------- OlayKarti
class OlayKarti(QFrame):
    """Kart görünümü (§16.2): 320x296; kapak 72x128, çip, en çok yazılan çipleri, mini hız grafiği, dosya ikonları, etiket, eylemler."""
    olayAcildi = Signal(object)
    etiketIstegi = Signal(object, str)
    menuIstegi = Signal(object, QPoint)
    kickIstegi = Signal(object)
    klasorIstegi = Signal(object)
    secimIstegi = Signal(object, bool)
    kesitEylem = Signal(object, str)

    def __init__(self, olay, parent=None):
        super().__init__(parent)
        self.olay = olay
        self.setObjectName("Kart")
        self.setProperty("tiklanabilir", True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(296)
        self.setMinimumWidth(320)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        kok = QVBoxLayout(self)
        kok.setContentsMargins(16, 16, 16, 12)
        kok.setSpacing(8)
        ust = QHBoxLayout()
        ust.setSpacing(12)
        self.kapak = K.KapakKucuk(128)
        self.kapak.tiklandi.connect(lambda: self.olayAcildi.emit(self.olay))
        ust.addWidget(self.kapak, 0, Qt.AlignTop)
        kol = QVBoxLayout()
        kol.setSpacing(2)
        satir = QHBoxLayout()
        satir.setSpacing(6)
        from arayuz.ortak.v3_bilesenler import PuanRozeti
        self.rozet = PuanRozeti(None, 28)
        satir.addWidget(self.rozet)
        self.no_et = QLabel(olay_no(olay))
        self.no_et.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2}; background:transparent;")
        satir.addWidget(self.no_et)
        ad = KisaEtiket(B.gosterim_adi(olay.yayinci))
        ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        satir.addWidget(ad, 1)
        kol.addLayout(satir)
        pu = QLabel(B.kat(olay.puan))
        pu.setStyleSheet(f"{T.tip_qss('sayi_l')} color:{T.SARI}; background:transparent;")
        kol.addWidget(pu)
        zm = KisaEtiket(f"{olay.saat} · VOD {olay.vod_zamani}" if olay.vod_zamani else f"{olay.saat} · {OlayTablosu._tarih_kisa(olay.tarih)}")
        zm.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        kol.addWidget(zm)
        kol.addSpacing(4)
        self.cip = K.KesitCipi("satir", ikinci_satir=True)
        self.cip.eylem.connect(lambda e: self.kesitEylem.emit(self.olay, e))
        kol.addWidget(self.cip)
        kol.addStretch(1)
        ust.addLayout(kol, 1)
        kok.addLayout(ust)
        cip = QWidget()
        ak = AkisDuzeni(cip, 6, 6)
        for e in olay.en_cok_yazilanlar[:2]:
            m = metin_temiz(e.metin)
            c = Cip(f"{B.kisalt(m, 12)} ×{e.adet}", "notr")
            c.setToolTip(m)
            ak.addWidget(c)
        if len(olay.en_cok_yazilanlar) > 2:
            ak.addWidget(Cip(f"+{len(olay.en_cok_yazilanlar) - 2}", "notr"))
        if not olay.en_cok_yazilanlar:
            ak.addWidget(Cip("Tekrarlanan mesaj yok", "gri"))
        cip.setFixedHeight(26)
        kok.addWidget(cip)
        self.grafik = MiniHiz()
        self.grafik.setFixedHeight(48)
        kok.addWidget(self.grafik)
        alt = QHBoxLayout()
        alt.setSpacing(4)
        self.dosya_ik = []
        for _ in DOSYA_SLOTLARI:
            l = QLabel()
            l.setFixedSize(20, 20)
            alt.addWidget(l)
            self.dosya_ik.append(l)
        alt.addStretch()
        self.etiket_yer = QHBoxLayout()
        self.etiket_yer.setSpacing(6)
        alt.addLayout(self.etiket_yer)
        for ik, ip, sig in (("external-link", "Kick'te aç", self.kickIstegi), ("folder-open", "Klasörü aç", self.klasorIstegi)):
            d = ikon_dugme(ik, ip, "hayalet", 32)
            d.clicked.connect(lambda _=False, s=sig: s.emit(self.olay))
            alt.addWidget(d)
        d = ikon_dugme("ellipsis", "Diğer işlemler", "hayalet", 32)
        d.clicked.connect(lambda: self.menuIstegi.emit(self.olay, d.mapToGlobal(QPoint(0, d.height()))))
        alt.addWidget(d)
        kok.addLayout(alt)
        # seçim onay kutusu: kapağın sol üstünde
        self.onay = _KartOnay(self.kapak)
        self.onay.move(4, 4)
        self.onay.degisti.connect(lambda b: self.secimIstegi.emit(self.olay, b))
        self.onay.hide()
        self._secimde = False
        self.etiket_guncelle()

    def secim_ata(self, secili: bool, herhangi: bool):
        self.onay.ata(secili)
        self._secimde = herhangi
        self.onay.setVisible(secili or herhangi)
        self.setStyleSheet(f"QFrame#Kart {{ background:{T.KART}; border:1px solid {T.MARKA if secili else T.CIZGI}; border-radius:{T.R_KART}px; }}" if secili else "")

    def enterEvent(self, e):
        self.onay.show()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._secimde and not self.onay.secili:
            self.onay.hide()
        super().leaveEvent(e)

    def deger_ata(self, d):
        """Video değeri rozeti (tasarım v3.2); d: {video_puani, gerekce, ...} ya da None (puanlanmadı)."""
        d = d or {}
        g = d.get("gerekce") or ("" if d.get("video_puani") is not None else "Puanlanmadı. Üstteki 'Hepsini puanla' ile video değeri hesaplanır.")
        self.rozet.ayarla(d.get("video_puani"), g)

    def kesit_ata(self, d, motor=None):
        self.cip.ata(d, motor, self.olay.yayinci)
        self.kapak.ata(d)

    def etiket_guncelle(self):
        temizle(self.etiket_yer)
        o = self.olay
        if o.etiket is None:
            for ik, ip, e in (("thumbs-up", "Gerçek olarak işaretle", "gercek"), ("thumbs-down", "Sahte olarak işaretle", "sahte")):
                d = ikon_dugme(ik, ip, "ikincil", 32)
                d.clicked.connect(lambda _=False, e=e: self.etiketIstegi.emit(self.olay, e))
                self.etiket_yer.addWidget(d)
        elif o.etiket == "gercek":
            self.etiket_yer.addWidget(Cip("Gerçek", "canli", "check", tiklanabilir=False))
        else:
            c = Cip("Sahte", "hata", "x")           # sebep yer açmak için ipucunda
            c.setToolTip(("Sahte: " + o.sebep) if o.sebep else "Sahte olarak etiketlendi")
            self.etiket_yer.addWidget(c)

    def dosyalari_ata(self, d: dict):
        for l, slot in zip(self.dosya_ik, DOSYA_SLOTLARI):
            ik, renk, ip = slot_ikon_renk(slot, dosya_slot_durumu(d, slot))
            l.setPixmap(piksel(ik, 16, renk))
            l.setToolTip(ip)

    def hiz_ata(self, sayilar, olay_kova, pencere):
        self.grafik.ata(sayilar, olay_kova, pencere)

    def yorum_ata(self, yollar):
        """Kart görünümünde yorum şeridi yok (Olay Detay'da); uyumluluk için boş."""

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.olayAcildi.emit(self.olay)
        super().mouseReleaseEvent(e)


class _KartOnay(QWidget):
    degisti = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(20, 20)
        self.secili = False
        self.setCursor(Qt.PointingHandCursor)

    def ata(self, b):
        self.secili = b
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        if not self.secili:
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(0, 0, 0, 140))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(0, 0, 20, 20), 5, 5)
        OlayTablosu.onay_ciz(p, QRectF(0, 0, 20, 20), 1 if self.secili else 0)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.secili = not self.secili
            self.update()
            self.degisti.emit(self.secili)


# --------------------------------------------------------------------------- FiltreCubugu
@dataclass
class FiltreDurumu:
    tarih: str = "bugun"                    # bugun|dun|7|30|tumu|ozel
    ozel: tuple | None = None               # (iso_bas, iso_bit)
    yayincilar: set = field(default_factory=set)
    etiket: str | None = None               # None|etiketsiz|gercek|sahte
    puan_min: float = 0.0
    puan_max: float | None = None
    arama: str = ""
    siralama: str = "deger"                 # deger (video değeri, varsayılan)|yeni|eski|puan_cok|puan_az|yayinci
    sekme: str = "videoluk"                 # videoluk|tumu (Olaylar sekmeleri; hiçbir olay silinmez)
    kesit_bekleyen: bool = False
    kesit: str | None = None                # None|hazir|iniyor_kuyrukta|basarisiz|kapali


TARIH_ADLARI = {"bugun": "Bugün", "dun": "Dün", "7": "Son 7 gün", "30": "Son 30 gün", "tumu": "Tümü", "ozel": "Özel aralık"}
SIRA_ADLARI = {"deger": "Puana göre", "yeni": "Saate göre ↓", "eski": "Saate göre ↑", "puan_cok": "Güç puanına göre ↓", "puan_az": "Güç puanına göre ↑", "yayinci": "Yayıncı A-Z"}
ETIKET_ADLARI = {None: "Hepsi", "etiketsiz": "Etiketsiz", "gercek": "Gerçek", "sahte": "Sahte"}


def tarih_gunleri(durum: FiltreDurumu, bugun_iso: str, mevcut: list[str]) -> list[str]:
    """Filtreye giren günler (mevcut klasör günleriyle kesişir), yeniden eskiye."""
    bugun = date.fromisoformat(bugun_iso)
    if durum.tarih == "bugun":
        hedef = {bugun_iso}
    elif durum.tarih == "dun":
        hedef = {(bugun - timedelta(days=1)).isoformat()}
    elif durum.tarih in ("7", "30"):
        n = int(durum.tarih)
        hedef = {(bugun - timedelta(days=i)).isoformat() for i in range(n)}
    elif durum.tarih == "ozel" and durum.ozel:
        a, b = durum.ozel
        return [g for g in mevcut if a <= g <= b]
    else:
        return list(mevcut)
    return [g for g in mevcut if g in hedef]


KESIT_ADLARI = {None: "Hepsi", "hazir": "Hazır", "iniyor_kuyrukta": "İniyor / Kuyrukta", "basarisiz": "Başarısız", "kapali": "Kapalı / Yok"}
_KESIT_GRUP = {"hazir": ("hazir",), "iniyor_kuyrukta": ("iniyor", "kuyrukta", "isleniyor", "vod_bekleniyor"), "basarisiz": ("basarisiz",),
               "kapali": ("kapali", "yok")}


def filtrele(olaylar, d: FiltreDurumu, dosyalar: dict | None = None, arama_kumesi: set | None = None, kesitler: dict | None = None,
             degerler: dict | None = None):
    """Olay listesini FiltreDurumu'na göre süz ve sırala. degerler: olay_id -> video değeri sözlüğü (Videoluk sekmesi + 'deger' sırası)."""
    cik = []
    dg = degerler or {}
    for o in olaylar:
        if d.sekme == "videoluk" and not (dg.get(o.olay_id) or {}).get("videoluk"):
            continue
        if d.yayincilar and o.yayinci not in d.yayincilar:
            continue
        if d.etiket == "etiketsiz" and o.etiket is not None:
            continue
        if d.etiket in ("gercek", "sahte") and o.etiket != d.etiket:
            continue
        if o.puan < d.puan_min or (d.puan_max is not None and o.puan > d.puan_max):
            continue
        if d.kesit_bekleyen and o.kesit_var:
            continue
        if d.kesit:
            kd = (kesitler or {}).get(o.olay_id)
            if (kd.durum if kd is not None else "yok") not in _KESIT_GRUP[d.kesit]:
                continue
        if d.arama and arama_kumesi is not None and o.olay_id not in arama_kumesi:
            continue
        cik.append(o)
    key = {"deger": (lambda o: ((dg.get(o.olay_id) or {}).get("video_puani") is not None, (dg.get(o.olay_id) or {}).get("video_puani") or 0, o.puan), True),
           "yeni": (lambda o: o.an, True), "eski": (lambda o: o.an, False), "puan_cok": (lambda o: o.puan, True),
           "puan_az": (lambda o: o.puan, False), "yayinci": (lambda o: (o.yayinci, -o.an), False)}[d.siralama]
    cik.sort(key=key[0], reverse=key[1])
    return cik


class _MenuDugme(QPushButton):
    """Açılır menü düğmesi: [ikon] Ad: Değer ⌄ — genişlik metne göre, asla kesilmez."""

    def __init__(self, ad, parent=None):
        super().__init__(parent)
        self._ad = ad
        self.setProperty("tur", "ikincil")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(40)
        self.setIcon(ikon("chevron-down", 16, T.YAZI2))
        self.setLayoutDirection(Qt.RightToLeft)       # ikon sağda
        self.setIconSize(QSize(16, 16))
        self.deger("")

    def deger(self, d, aktif=False, yalniz=False):
        tam = d if (yalniz and d) else (f"{self._ad}: {d}" if d else self._ad)
        # Etkin süzgeçte düğme yalnız adı gösterir (sarı çerçeve = etkin); değer altındaki çiplerde ve ipucunda. Böylece tek satır sığar.
        kisa = self._ad if (aktif and d and not yalniz) else self.fontMetrics().elidedText(tam, Qt.ElideRight, 150)
        self.setText(kisa)
        self.setToolTip(tam if kisa != tam else "")
        self.setStyleSheet(f"QPushButton {{ border-color:{T.SARI if aktif else T.CIZGI_GUCLU}; }}")
        self.setFixedWidth(self.sizeHint().width() + 12)


class FiltreCubugu(QWidget):
    """Arama + Tarih/Yayıncı/Etiket/Puan açılırları + sıralama + görünüm anahtarı + silinebilir aktif filtre çipleri (§6.2)."""
    degisti = Signal()
    aramaDegisti = Signal(str)
    gorunumDegisti = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.d = FiltreDurumu()
        self.gorunum = "tablo"
        self._yayincilar: list = []        # [(slug, canli)]
        kok = QVBoxLayout(self)
        kok.setContentsMargins(0, 0, 0, 0)
        kok.setSpacing(10)
        self.akis_w = QWidget()
        self.akis = AkisDuzeni(self.akis_w, 8, 8)      # dar alanda düğmeler alt satıra kayar; üst üste binme / kesilme yok
        kok.addWidget(self.akis_w)
        # arama
        self.ara = QLineEdit()
        self.ara.setPlaceholderText("Ara (ör. oha)")
        self.ara.setToolTip("Mesajlarda ara (ör. oha)")
        self.ara.setFixedSize(140, 40)
        self.ara.addAction(ikon("search", 16, T.YAZI3), QLineEdit.LeadingPosition)
        self.ara.setClearButtonEnabled(True)
        self.ara.setAccessibleName("Mesajlarda ara")
        self._ara_t = QTimer(self)
        self._ara_t.setSingleShot(True)
        self._ara_t.setInterval(250)
        self._ara_t.timeout.connect(self._ara_bitti)
        self.ara.textChanged.connect(lambda _: self._ara_t.start())
        self.b_tarih, self.b_yayinci, self.b_etiket, self.b_puan = (_MenuDugme("Tarih"), _MenuDugme("Yayıncı"),
                                                                    _MenuDugme("Etiket"), _MenuDugme("Puan"))
        self.b_kesit = _MenuDugme("Kesit")
        self.b_kesit.clicked.connect(self._kesit_menusu)
        self.b_tarih.clicked.connect(self._tarih_menusu)
        self.b_yayinci.clicked.connect(self._yayinci_menusu)
        self.b_etiket.clicked.connect(self._etiket_menusu)
        self.b_puan.clicked.connect(self._puan_menusu)
        self.b_sira = _MenuDugme("Sırala")
        self.b_sira.clicked.connect(self._sira_menusu)
        self.b_suzgec = _MenuDugme("Süzgeçler")       # dar pencerede Etiket / Puan / Kesit burada toplanır (etkin sayısı parantezde)
        self.b_suzgec.clicked.connect(self._suzgec_menusu)
        self.b_suzgec.hide()
        self._dar = False
        # görünüm anahtarı
        self.gor_tablo = ikon_dugme("table-2", "Tablo görünümü", "ikincil", 40)
        self.gor_kart = ikon_dugme("layout-grid", "Kart görünümü", "ikincil", 40)
        for b in (self.gor_tablo, self.gor_kart):
            b.setCheckable(True)
        self.gor_tablo.setChecked(True)
        self.gor_tablo.clicked.connect(lambda: self.gorunum_ata("tablo"))
        self.gor_kart.clicked.connect(lambda: self.gorunum_ata("kart"))
        self.cipler = QWidget()
        self.cip_duzen = AkisDuzeni(self.cipler, 8, 6)
        kok.addWidget(self.cipler)
        self.cipler.hide()
        for w in (self.ara, self.b_tarih, self.b_yayinci, self.b_etiket, self.b_puan, self.b_kesit, self.b_suzgec, self.b_sira, self.gor_tablo, self.gor_kart):
            self.akis.addWidget(w)
        self._yenile()

    # ---- dış API
    def durum(self) -> FiltreDurumu:
        return self.d

    def set_yayincilar(self, liste):
        self._yayincilar = list(liste)

    def odak_arama(self):
        self.ara.setFocus()
        self.ara.selectAll()

    def temizle_arama(self):
        self.ara.clear()

    def gorunum_ata(self, g, yay=True):
        self.gorunum = g
        self.gor_tablo.setChecked(g == "tablo")
        self.gor_kart.setChecked(g == "kart")
        if yay:
            self.gorunumDegisti.emit(g)

    def tarih_ata(self, t):
        self.d.tarih = t
        self._yenile()
        self.degisti.emit()

    def kesit_bekleyen_ata(self, b):
        self.d.kesit_bekleyen = b
        self._yenile()
        self.degisti.emit()

    def temizle(self):
        a, s = self.d.siralama, self.d.tarih
        self.d = FiltreDurumu(tarih="bugun", siralama=a, sekme=self.d.sekme)
        self.ara.blockSignals(True)
        self.ara.clear()
        self.ara.blockSignals(False)
        self._yenile()
        self.degisti.emit()
        self.aramaDegisti.emit("")

    # ---- menüler
    def _menu(self):
        m = QMenu(self)
        m.setMinimumWidth(180)
        return m

    def _tarih_menusu(self):
        m = self._menu()
        for k in ("bugun", "dun", "7", "30", "tumu"):
            a = m.addAction(TARIH_ADLARI[k])
            a.setCheckable(True)
            a.setChecked(self.d.tarih == k)
            a.triggered.connect(lambda _=False, k=k: self.tarih_ata(k))
        m.addSeparator()
        m.addAction("Özel aralık…").triggered.connect(self._ozel_aralik)
        m.exec(self.b_tarih.mapToGlobal(QPoint(0, self.b_tarih.height() + 4)))

    def _ozel_aralik(self):
        dlg = DiyalogTaban(self, 420, "Özel tarih aralığı")
        satir = QHBoxLayout()
        a, b = QDateEdit(), QDateEdit()
        for w in (a, b):
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd.MM.yyyy")
            w.setDate(QDate.currentDate())
            w.setMinimumHeight(40)
        a.setDate(QDate.currentDate().addDays(-7))
        satir.addWidget(a)
        satir.addWidget(etiket("→", "govde", T.YAZI2))
        satir.addWidget(b)
        dlg.govde.addLayout(satir)
        dlg.butonlar("Vazgeç", "Uygula")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            x, y = a.date(), b.date()
            if x > y:
                x, y = y, x
            self.d.ozel = (x.toString("yyyy-MM-dd"), y.toString("yyyy-MM-dd"))
            self.tarih_ata("ozel")

    def _yayinci_menusu(self):
        m = self._menu()
        for slug, canli in self._yayincilar:
            a = m.addAction(("● " if canli else "○ ") + B.gosterim_adi(slug))
            a.setCheckable(True)
            a.setChecked(slug in self.d.yayincilar)
            a.triggered.connect(lambda ch, slug=slug: self._yayinci_sec(slug, ch))
        m.exec(self.b_yayinci.mapToGlobal(QPoint(0, self.b_yayinci.height() + 4)))

    def _yayinci_sec(self, slug, ch):
        (self.d.yayincilar.add if ch else self.d.yayincilar.discard)(slug)
        self._yenile()
        self.degisti.emit()

    def _etiket_menusu(self):
        m = self._menu()
        for k, ad in ETIKET_ADLARI.items():
            a = m.addAction(ad)
            a.setCheckable(True)
            a.setChecked(self.d.etiket == k)
            a.triggered.connect(lambda _=False, k=k: self._etiket_sec(k))
        m.exec(self.b_etiket.mapToGlobal(QPoint(0, self.b_etiket.height() + 4)))

    def _etiket_sec(self, k):
        self.d.etiket = k
        self._yenile()
        self.degisti.emit()

    def _kesit_menusu(self):
        m = self._menu()
        for k, ad in KESIT_ADLARI.items():
            a = m.addAction(ad)
            a.setCheckable(True)
            a.setChecked(self.d.kesit == k)
            a.triggered.connect(lambda _=False, k=k: self.kesit_ata(k))
        m.exec(self.b_kesit.mapToGlobal(QPoint(0, self.b_kesit.height() + 4)))

    def kesit_ata(self, k):
        self.d.kesit = k
        self._yenile()
        self.degisti.emit()

    def _puan_menusu(self, bagla=None):
        m = self._menu()
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(8)
        satir = QHBoxLayout()
        en_az, en_cok = QDoubleSpinBox(), QDoubleSpinBox()
        for s in (en_az, en_cok):
            s.setDecimals(1)
            s.setRange(0, 999.9)
            s.setSuffix("x")
            s.setFixedWidth(96)
            s.setLocale(self.locale())
        en_az.setValue(self.d.puan_min)
        en_cok.setSpecialValueText("∞")
        en_cok.setValue(self.d.puan_max if self.d.puan_max is not None else 0)
        satir.addWidget(etiket("En az", "kucuk", T.YAZI2))
        satir.addWidget(en_az)
        satir.addWidget(etiket("En çok", "kucuk", T.YAZI2))
        satir.addWidget(en_cok)
        l.addLayout(satir)
        hizli = QHBoxLayout()
        for ad, v in (("5x+", 5.0), ("10x+", 10.0)):
            c = Cip(ad, "notr", tiklanabilir=True)
            c.tiklandi.connect(lambda v=v: (en_az.setValue(v), en_cok.setValue(0)))
            hizli.addWidget(c)
        hizli.addStretch()
        uyg = Dugme("Uygula", "birincil", None, 36)
        hizli.addWidget(dugme_kilitle(uyg))
        l.addLayout(hizli)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(w)
        m.addAction(wa)

        def uygula():
            self.d.puan_min = en_az.value()
            self.d.puan_max = en_cok.value() if en_cok.value() > 0 else None
            m.close()
            self._yenile()
            self.degisti.emit()
        uyg.clicked.connect(uygula)
        b = bagla or self.b_puan
        m.exec(b.mapToGlobal(QPoint(0, b.height() + 4)))

    DAR_ESIK = 800      # bu genişlikten dar: Etiket/Puan/Kesit "Süzgeçler" menüsüne girer

    def resizeEvent(self, e):
        super().resizeEvent(e)
        dar = self.width() < self.DAR_ESIK
        if dar != self._dar:
            self._dar = dar
            self._yenile()

    def _suzgec_sayisi(self):
        d = self.d
        return int(d.etiket is not None) + int(d.puan_min > 0 or d.puan_max is not None) + int(d.kesit is not None or bool(d.kesit_bekleyen))

    def _suzgec_menusu(self):
        m = self._menu()
        sub = m.addMenu("Etiket" + (": " + ETIKET_ADLARI[self.d.etiket] if self.d.etiket else ""))
        for k, ad in ETIKET_ADLARI.items():
            a = sub.addAction(ad); a.setCheckable(True); a.setChecked(self.d.etiket == k)
            a.triggered.connect(lambda _=False, k=k: self._etiket_sec(k))
        sub = m.addMenu("Kesit" + (": " + KESIT_ADLARI[self.d.kesit] if self.d.kesit else ""))
        for k, ad in KESIT_ADLARI.items():
            a = sub.addAction(ad); a.setCheckable(True); a.setChecked(self.d.kesit == k)
            a.triggered.connect(lambda _=False, k=k: self.kesit_ata(k))
        a = m.addAction("Puan" + (": " + self._puan_metni() if (self.d.puan_min > 0 or self.d.puan_max is not None) else "") + "…")
        a.triggered.connect(lambda: self._puan_menusu(self.b_suzgec))
        if self._suzgec_sayisi():
            m.addSeparator()
            m.addAction("Bu süzgeçleri temizle").triggered.connect(self._suzgec_temizle)
        m.exec(self.b_suzgec.mapToGlobal(QPoint(0, self.b_suzgec.height() + 4)))

    def _suzgec_temizle(self):
        self.d.etiket, self.d.kesit, self.d.kesit_bekleyen = None, None, False
        self.d.puan_min, self.d.puan_max = 0.0, None
        self._yenile()
        self.degisti.emit()

    def _sira_menusu(self):
        m = self._menu()
        for k, ad in SIRA_ADLARI.items():
            a = m.addAction(ad)
            a.setCheckable(True)
            a.setChecked(self.d.siralama == k)
            a.triggered.connect(lambda _=False, k=k: self.sirala(k))
        m.exec(self.b_sira.mapToGlobal(QPoint(0, self.b_sira.height() + 4)))

    def sirala(self, k):
        self.d.siralama = k
        self._yenile()
        self.degisti.emit()

    def _ara_bitti(self):
        self.d.arama = self.ara.text().strip()
        self._yenile()
        self.aramaDegisti.emit(self.d.arama)

    # ---- görünüm
    def _yenile(self):
        d = self.d
        tar = TARIH_ADLARI[d.tarih]
        if d.tarih == "ozel" and d.ozel:
            tar = f"{d.ozel[0][5:]} → {d.ozel[1][5:]}"
        self.b_tarih.deger(tar, d.tarih != "bugun")
        self.b_yayinci.deger(", ".join(B.gosterim_adi(x) for x in sorted(d.yayincilar))[:24] if d.yayincilar else "",
                             bool(d.yayincilar))
        self.b_etiket.deger(ETIKET_ADLARI[d.etiket] if d.etiket else "", d.etiket is not None)
        self.b_puan.deger(self._puan_metni() if (d.puan_min > 0 or d.puan_max is not None) else "", d.puan_min > 0 or d.puan_max is not None)
        self.b_kesit.deger(KESIT_ADLARI[d.kesit] if d.kesit else "", d.kesit is not None)
        self.b_sira.deger(SIRA_ADLARI[d.siralama], False, yalniz=True)
        n = self._suzgec_sayisi()
        self.b_suzgec.deger(f"Süzgeçler ({n})" if n else "Süzgeçler", n > 0, yalniz=True)
        self.b_suzgec.setVisible(self._dar); self.b_suzgec.setProperty("satirBasi", self._dar)     # dar: 1. satır arama+Tarih+Yayıncı, 2. satır Süzgeçler+Sırala+görünüm
        for b in (self.b_etiket, self.b_puan, self.b_kesit): b.setVisible(not self._dar)
        self.akis.invalidate()
        # aktif filtre çipleri
        temizle(self.cip_duzen)
        cipler = []
        if d.tarih != "bugun":
            cipler.append((f"Tarih: {tar}", lambda: self._kaldir("tarih")))
        for y in sorted(d.yayincilar):
            cipler.append((f"Yayıncı: {B.gosterim_adi(y)}", lambda y=y: self._kaldir("yayinci", y)))
        if d.etiket:
            cipler.append((f"Etiket: {ETIKET_ADLARI[d.etiket]}", lambda: self._kaldir("etiket")))
        if d.puan_min > 0 or d.puan_max is not None:
            cipler.append((f"Puan: {self._puan_metni()}", lambda: self._kaldir("puan")))
        if d.kesit_bekleyen:
            cipler.append(("Kesit bekleyenler", lambda: self._kaldir("kesit")))
        if d.kesit:
            cipler.append((f"Kesit: {KESIT_ADLARI[d.kesit]}", lambda: self._kaldir("kesit2")))
        if d.arama:
            cipler.append((f"Arama: {B.kisalt(d.arama, 20)}", lambda: self._kaldir("arama")))
        for metin, cb in cipler:
            c = Cip(metin, "sari", kapat=True)
            c.tiklandi.connect(cb)
            self.cip_duzen.addWidget(c)
        if cipler:
            tmz = Dugme("Filtreleri temizle", "hayalet", None, 36)
            tmz.clicked.connect(self.temizle)
            self.cip_duzen.addWidget(dugme_kilitle(tmz))
        self.cipler.setVisible(bool(cipler))

    def _puan_metni(self):
        d = self.d
        if d.puan_min <= 0 and d.puan_max is None:
            return "Hepsi"
        return f"{B.sayi(d.puan_min, 1)}–{'∞' if d.puan_max is None else B.sayi(d.puan_max, 1)}x"

    def _kaldir(self, ne, deger=None):
        d = self.d
        if ne == "tarih":
            d.tarih = "bugun"
        elif ne == "yayinci":
            d.yayincilar.discard(deger)
        elif ne == "etiket":
            d.etiket = None
        elif ne == "puan":
            d.puan_min, d.puan_max = 0.0, None
        elif ne == "kesit":
            d.kesit_bekleyen = False
        elif ne == "kesit2":
            d.kesit = None
        elif ne == "arama":
            self.ara.clear()
            return
        self._yenile()
        self.degisti.emit()

    def aktif_filtre_var(self) -> bool:
        d = self.d
        return bool(d.yayincilar or d.etiket or d.puan_min > 0 or d.puan_max is not None or d.arama or d.kesit_bekleyen or d.kesit is not None)
