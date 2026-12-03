"""Gömülü video oynatıcı (tasarım §16.3.3): QMediaPlayer + VideoYuzey (QQuickWidget, yerel alt pencere yok), sekmeler (Kesit · Geniş · Tepki · Taslak),
işaretli zaman çubuğu, durum panelleri, klip oynatma. Sayfa kapanınca `birak()` ile dosya bırakılır."""
from __future__ import annotations

import logging
import os
import subprocess
import sys

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QStackedLayout,
                               QToolTip, QVBoxLayout, QWidget)

from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import Dugme, KisaEtiket, dugme_kilitle
from arayuz.ortak.ikon import ikon, piksel
from arayuz.ortak.tam_ekran import TamEkran

# Donanım çözme (VA-API/NVDEC): Qt 6.12 FFmpeg arka ucu Linux'ta varsayılan olarak donanım çözücü ARAMIYOR ("No HW decoder found").
# Değişken çözücü açılırken okunur; başarısızsa Qt sessizce yazılıma düşer. Kullanıcı kendi ayarladıysa dokunulmaz. Yalnız Olay Detay oynatıcısını etkiler
# (Yayıncı Detay canlı videosu libmpv kullanır).
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "vaapi,cuda")

try:
    from .mpv_once import once as _mpv_once; _mpv_once()
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from .video_yuzey import VideoYuzey
    MM_VAR = True
except Exception:       # noqa — QtMultimedia kurulu değilse oynatıcı "oynatılamadı" gösterir
    MM_VAR = False

SEKMELER = [("kesit", "Kesit", "kesit.mp4"), ("genis", "Geniş", "kesit_genis.mp4"), ("tepki", "Tepki", "tepki.mp4"), ("taslak", "Taslak", "taslak.mp4")]
log = logging.getLogger("olayani.arayuz.oynatici")
KUTU = {"S": (544, 306), "M": (544, 306), "L": (668, 376)}


def sure_metni(ms: float) -> str:
    sn = max(0, int(ms // 1000))
    return f"{sn // 3600}:{sn % 3600 // 60:02d}:{sn % 60:02d}" if sn >= 3600 else f"{sn // 60}:{sn % 60:02d}"


def _ayar() -> QSettings:
    return QSettings("OlayAni", "arayuz")


# --------------------------------------------------------------------------- sekme seçici
class SekmeSecici(QWidget):
    secildi = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self._d: dict[str, QPushButton] = {}
        self.secili = ""
        for ad, metin, _ in SEKMELER:
            b = QPushButton(metin)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            b.setFixedHeight(36)
            b.clicked.connect(lambda _=False, a=ad: self.secildi.emit(a))
            self._d[ad] = b
            h.addWidget(b)
        h.addStretch(1)
        self._stil()

    def _stil(self):
        for ad, b in self._d.items():
            sec = ad == self.secili
            b.setStyleSheet(f"QPushButton {{ background:transparent; border:none; border-bottom:2px solid {T.SARI if sec else 'transparent'};"
                            f" border-radius:0; padding:0 12px; min-height:34px; font-weight:600; color:{T.YAZI if sec else T.YAZI2}; }}"
                            f"QPushButton:hover {{ color:{T.YAZI}; background:transparent; }}"
                            f"QPushButton:disabled {{ color:{T.YAZI3}; border-bottom:2px solid transparent; }}"
                            f"QPushButton:focus {{ border-bottom:2px solid {T.SARI}; }}")
            b.setMinimumWidth(b.sizeHint().width())

    def sec(self, ad: str):
        self.secili = ad
        self._stil()

    def etkin_ata(self, ad: str, etkin: bool, ipucu: str = ""):
        b = self._d[ad]
        b.setEnabled(etkin)
        b.setToolTip("" if etkin else ipucu)


# --------------------------------------------------------------------------- zaman çubuğu
class ZamanCubugu(QWidget):
    """Ray + işaretler (olay anı, tepki anı) + (taslakta) bölümler. `ara(ms)` yayar."""
    ara = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setMouseTracking(True)
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.sure, self.poz = 0, 0
        self.olay_sn = 0.0
        self.tepki_sn = 0.0
        self.an_sn = 0.0            # kullanıcının "Asıl an burada" işareti (0 = yok)
        self.bolumler: list = []
        self._hover = None
        self._surukle = False
        self.setFocusPolicy(Qt.NoFocus)

    def ata(self, sure_ms, poz_ms):
        self.sure, self.poz = max(0, int(sure_ms)), max(0, int(poz_ms))
        self.update()

    def isaret_ata(self, olay_sn=0.0, tepki_sn=0.0, bolumler=None, an_sn=0.0):
        self.olay_sn, self.tepki_sn, self.bolumler = float(olay_sn or 0), float(tepki_sn or 0), list(bolumler or [])
        self.an_sn = float(an_sn or 0)
        self.update()

    def _x(self, ms):
        w = self.width() - 12
        return 6 + (w * ms / self.sure if self.sure else 0)

    def _ms(self, x):
        w = self.width() - 12
        return int(max(0, min(1.0, (x - 6) / w)) * self.sure) if w > 0 else 0

    def _isaretler(self):
        s = []
        if self.sure and 0 < self.olay_sn * 1000 <= self.sure:
            s.append(("olay", self.olay_sn))
        if self.sure and 0 < self.tepki_sn * 1000 <= self.sure:
            s.append(("tepki", self.tepki_sn))
        if self.sure and 0 < self.an_sn * 1000 <= self.sure:
            s.append(("an", self.an_sn))
        return s

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        kalin = 10 if (self._hover is not None or self._surukle) else 6
        cy = 23
        x0, x1 = 6, self.width() - 6
        p.setPen(Qt.NoPen)
        if self.bolumler and self.sure:
            renkler = {"tepki": T.renk_a(T.BILGI, .45), "olay": QColor(T.CIZGI_GUCLU), "tepki_tekrar": T.renk_a(T.MARKA, .5)}
            for b in self.bolumler:
                bx0, bx1 = self._x(b["baslangic_sn"] * 1000) + 1, self._x(b["bitis_sn"] * 1000) - 1
                p.setBrush(renkler.get(b.get("ad"), QColor(T.CIZGI_GUCLU)))
                p.drawRoundedRect(QRectF(bx0, cy - kalin / 2, max(2, bx1 - bx0), kalin), 3, 3)
        else:
            p.setBrush(QColor(T.CIZGI_GUCLU))
            p.drawRoundedRect(QRectF(x0, cy - kalin / 2, x1 - x0, kalin), 3, 3)
        if self.sure:
            px = self._x(self.poz)
            p.setBrush(QColor(T.SARI))
            p.setClipRect(QRectF(0, 0, px, self.height()))
            if self.bolumler:
                for b in self.bolumler:
                    p.drawRoundedRect(QRectF(self._x(b["baslangic_sn"] * 1000) + 1, cy - kalin / 2,
                                             max(2, self._x(b["bitis_sn"] * 1000) - self._x(b["baslangic_sn"] * 1000) - 2), kalin), 3, 3)
            else:
                p.drawRoundedRect(QRectF(x0, cy - kalin / 2, x1 - x0, kalin), 3, 3)
            p.setClipping(False)
            if self._hover is not None or self._surukle:
                p.drawEllipse(QPointF(px, cy), 6, 6)
        for tur, sn in self._isaretler():
            x = self._x(sn * 1000)
            if tur == "olay":
                p.setPen(QPen(QColor(T.MARKA), 2))
                p.drawLine(QPointF(x, 6), QPointF(x, cy - 5))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.MARKA))
                p.drawPolygon(QPolygonF([QPointF(x - 4, 2), QPointF(x + 4, 2), QPointF(x, 9)]))
            elif tur == "an":       # yeşil çizgi + yuvarlak: "Asıl an burada"
                p.setPen(QPen(QColor(T.CANLI), 2))
                p.drawLine(QPointF(x, 6), QPointF(x, cy + 5))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.CANLI))
                p.drawEllipse(QPointF(x, 5), 4, 4)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.YAZI))
                p.drawPolygon(QPolygonF([QPointF(x, 3), QPointF(x + 4, 7), QPointF(x, 11), QPointF(x - 4, 7)]))

    def _isarete_degdi(self, x, y):
        if y > 18:
            return None
        for tur, sn in self._isaretler():
            if abs(self._x(sn * 1000) - x) <= 7:
                return tur, sn
        return None

    def mouseMoveEvent(self, e):
        x, y = e.position().x(), e.position().y()
        if self._surukle:
            self.ara.emit(self._ms(x))
        isr = self._isarete_degdi(x, y)
        self._hover = x
        if isr:
            QToolTip.showText(e.globalPosition().toPoint(), ({"olay": "Olay anı ", "an": "Asıl an "}.get(isr[0], "Tepki anı ")) + sure_metni(isr[1] * 1000), self)
        elif self.bolumler and self.sure:
            ad = next((b for b in self.bolumler if self._x(b["baslangic_sn"] * 1000) <= x <= self._x(b["bitis_sn"] * 1000)), None)
            ad_ = {"tepki": "Tepki", "olay": "Olay", "tepki_tekrar": "Tepki + yorumlar"}.get(ad.get("ad") if ad else "", "")
            QToolTip.showText(e.globalPosition().toPoint(), f"{ad_} · {sure_metni(self._ms(x))}" if ad_ else sure_metni(self._ms(x)), self)
        else:
            QToolTip.showText(e.globalPosition().toPoint(), sure_metni(self._ms(x)), self)
        self.update()

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.sure:
            return
        x, y = e.position().x(), e.position().y()
        isr = self._isarete_degdi(x, y)
        if isr:
            self.ara.emit(int(max(0, isr[1] - 3) * 1000) if isr[0] == "olay" else int(isr[1] * 1000))
            return
        self._surukle = True
        self.ara.emit(self._ms(x))

    def mouseReleaseEvent(self, e):
        self._surukle = False
        self.update()


# --------------------------------------------------------------------------- durum paneli
class _DurumPaneli(QWidget):
    istek = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background:{T.ZEMIN};")
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 16, 24, 16)
        v.setSpacing(8)
        v.setAlignment(Qt.AlignCenter)
        self.ik = QLabel()
        self.ik.setAlignment(Qt.AlignCenter)
        v.addWidget(self.ik)
        self.baslik = QLabel()
        self.baslik.setAlignment(Qt.AlignCenter)
        self.baslik.setWordWrap(True)
        self.baslik.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        v.addWidget(self.baslik)
        self.alt = QLabel()
        self.alt.setAlignment(Qt.AlignCenter)
        self.alt.setWordWrap(True)
        self.alt.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        v.addWidget(self.alt)
        self.cubuk = QFrame()
        self.cubuk.setFixedHeight(6)
        self.cubuk.setFixedWidth(220)
        self.cubuk.setStyleSheet(f"background:{T.CIZGI}; border-radius:3px;")
        self.dolgu = QFrame(self.cubuk)
        self.dolgu.setStyleSheet(f"background:{T.BILGI}; border-radius:3px;")
        self.dolgu.setGeometry(0, 0, 0, 6)
        v.addWidget(self.cubuk, 0, Qt.AlignCenter)
        self.dugmeler = QHBoxLayout()
        self.dugmeler.setSpacing(8)
        self.dugmeler.setAlignment(Qt.AlignCenter)
        v.addLayout(self.dugmeler)

    def goster(self, ikon_ad, renk, baslik, alt="", yuzde=None, dugmeler=()):
        self.ik.setPixmap(piksel(ikon_ad, 48, renk))
        self.baslik.setText(baslik)
        self.alt.setText(alt)
        self.alt.setVisible(bool(alt))
        self.cubuk.setVisible(yuzde is not None)
        if yuzde is not None:
            self.dolgu.setGeometry(0, 0, int(220 * max(0, min(100, yuzde)) / 100), 6)
        while self.dugmeler.count():
            it = self.dugmeler.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for ad, metin, tur in dugmeler:
            d = dugme_kilitle(Dugme(metin, tur, None, 36))
            d.clicked.connect(lambda _=False, a=ad: self.istek.emit(a))
            self.dugmeler.addWidget(d)


# --------------------------------------------------------------------------- oynatıcı
class Oynatici(QFrame):
    """istek(str): tekrar | elle | devam | al | yeniden_al | klasor. sekme_degisti(str)."""
    istek = Signal(str)
    sekme_degisti = Signal(str)
    an_istek = Signal(str, float)       # ("kesit"|"kesit_genis", video_sn): "Asıl an burada" basıldı
    an_geri_istek = Signal()            # [Geri al] basıldı
    tam_degisti = Signal(bool)          # tam ekrana girildi/çıkıldı (sayfa yerleşimi tam ekranda dokunulmaz)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Kart")
        self._an = None                 # (dosya, sn) | None
        self.olay = None
        self.d = None
        self.motor = None
        self.sekme = ""
        self._yol = ""
        self._mtime = 0
        self._klip = ""
        self._klip_baslik = ""
        self._hata_yol = ""
        self._sinif = "S"
        self._yuklendi = False
        self._tam = None
        kok = QVBoxLayout(self)
        kok.setContentsMargins(16, 8, 16, 12)
        kok.setSpacing(8)
        ust = QHBoxLayout()
        ust.setSpacing(8)
        self.sekmeler = SekmeSecici()
        self.sekmeler.secildi.connect(self.sekme_sec)
        ust.addWidget(self.sekmeler)
        ust.addStretch(1)
        self.b_an = dugme_kilitle(Dugme("Asıl an burada", "ikincil", "star", 36))
        self.b_an.setToolTip("Videoyu asıl anda durdur, bu düğmeye bas. Önerilen başlangıç payı bu işaretlerden hesaplanır.")
        self.b_an.clicked.connect(self._an_bas)
        self.b_an.setEnabled(False)
        ust.addWidget(self.b_an)
        kok.addLayout(ust)
        self._ust = ust
        self.klip_seridi = QFrame()
        self.klip_seridi.setStyleSheet(f"QFrame {{ background:{T.BILGI_SOLUK}; border-radius:{T.R_GIRIS}px; }}")
        ks = QHBoxLayout(self.klip_seridi)
        ks.setContentsMargins(12, 0, 4, 0)
        self.klip_et = KisaEtiket("")
        self.klip_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI}; background:transparent;")
        ks.addWidget(self.klip_et, 1)
        self.klip_don = Dugme("Kesite Dön", "hayalet", None, 36)
        self.klip_don.clicked.connect(self.kesite_don)
        ks.addWidget(dugme_kilitle(self.klip_don))
        self.klip_seridi.setFixedHeight(36)
        self.klip_seridi.hide()
        kok.addWidget(self.klip_seridi)
        # video kutusu
        self.kutu = QFrame()
        self.kutu.setStyleSheet(f"QFrame#VideoKutu {{ background:{T.ZEMIN}; border-radius:{T.R_KUCUK}px; }}")
        self.kutu.setObjectName("VideoKutu")
        self.kutu.setFixedSize(*KUTU["S"])
        self.yigin = QStackedLayout(self.kutu)
        self.yigin.setContentsMargins(0, 0, 0, 0)
        self.yigin.setStackingMode(QStackedLayout.StackOne)
        self.panel = _DurumPaneli()
        self.panel.istek.connect(self._panel_istek)
        self.yigin.addWidget(self.panel)
        self.oynat = None
        self.video = None
        if MM_VAR:
            try:
                self.video = VideoYuzey()
            except Exception as ex:      # noqa — QtQuick/RHI yok: oynatıcı "oynatılamadı" durumuna düşer
                log.warning("video yüzeyi kurulamadı: %s", ex); self.video = None
        if MM_VAR and self.video is not None:
            self.video.installEventFilter(self)
            self.yigin.addWidget(self.video)
            self.oynat = QMediaPlayer(self)
            self.ses = QAudioOutput(self)
            self.oynat.setAudioOutput(self.ses)
            self.oynat.setVideoOutput(self.video.cikis)
            self.oynat.positionChanged.connect(self._konum)
            self.oynat.durationChanged.connect(self._sure)
            self.oynat.playbackStateChanged.connect(self._durum_degisti)
            self.oynat.mediaStatusChanged.connect(self._medya_durumu)
            self.oynat.errorOccurred.connect(self._hata)
            a = _ayar()
            ses = a.value("oynatici/ses", 60)
            try:
                ses = int(ses)
            except (TypeError, ValueError):
                ses = 60
            self._sessiz = str(a.value("oynatici/sessiz", "false")).lower() == "true"
            self.ses.setVolume(ses / 100)
            self.ses.setMuted(self._sessiz)
        else:
            self._sessiz = False
            ses = 60
        self.boy_cipi = QLabel("16:9", self.kutu)
        self.boy_cipi.setStyleSheet(f"{T.tip_qss('mikro')} color:{T.YAZI}; background:rgba(0,0,0,160); border-radius:8px; padding:2px 8px;")
        self.boy_cipi.hide()
        kok.addWidget(self.kutu, 0, Qt.AlignHCenter)
        # kontrol çubuğu
        k = QHBoxLayout()
        k.setSpacing(8)
        self.b_oynat = self._ikon_d("play", "Oynat")
        self.b_oynat.clicked.connect(self.oynat_duraklat)
        k.addWidget(self.b_oynat)
        self.sure_et = QLabel("0:00 / 0:00")
        self.sure_et.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2};")
        self.sure_et.setMinimumWidth(QFontMetrics(T.tip("mono")).horizontalAdvance("99:59 / 99:59") + 4)
        k.addWidget(self.sure_et)
        self.cubuk = ZamanCubugu()
        self.cubuk.ara.connect(self.sar)
        k.addWidget(self.cubuk, 1)
        self.b_ses = self._ikon_d("volume-2", "Sessiz")
        self.b_ses.clicked.connect(self.sessiz_degistir)
        k.addWidget(self.b_ses)
        self.ses_k = QSlider(Qt.Horizontal)
        self.ses_k.setRange(0, 100)
        self.ses_k.setValue(ses)
        self.ses_k.setFixedWidth(72)
        self.ses_k.setAccessibleName("Ses düzeyi")
        self.ses_k.setStyleSheet(f"QSlider::groove:horizontal {{ height:4px; background:{T.CIZGI_GUCLU}; border-radius:2px; }}"
                                 f"QSlider::sub-page:horizontal {{ background:{T.SARI}; border-radius:2px; }}"
                                 f"QSlider::handle:horizontal {{ background:{T.SARI}; width:12px; height:12px; margin:-4px 0; border-radius:6px; }}")
        self.ses_k.valueChanged.connect(self._ses_degisti)
        k.addWidget(self.ses_k)
        self.b_tam = self._ikon_d("maximize-2", "Tam ekran (F)")
        self.b_tam.clicked.connect(self.tam_ekran)       # TamEkran.degistir (lazy)
        k.addWidget(self.b_tam)
        self.kontrol = QWidget()
        self.kontrol.setLayout(k)
        self.kontrol.setFixedHeight(48)
        k.setContentsMargins(0, 0, 0, 0)
        kok.addWidget(self.kontrol)
        # işaret onayı + geri al, pencere bilgisi
        self.an_seridi = QFrame()
        self.an_seridi.setStyleSheet(f"QFrame {{ background:{T.CANLI_SOLUK}; border-radius:{T.R_GIRIS}px; }}")
        asl = QHBoxLayout(self.an_seridi)
        asl.setContentsMargins(12, 0, 4, 0)
        self.an_et = KisaEtiket("")
        self.an_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI}; background:transparent;")
        asl.addWidget(self.an_et, 1)
        self.an_geri = dugme_kilitle(Dugme("Geri al", "hayalet", None, 36))
        self.an_geri.clicked.connect(self.an_geri_istek.emit)
        asl.addWidget(self.an_geri)
        self.an_seridi.setFixedHeight(36)
        self.an_seridi.hide()
        kok.addWidget(self.an_seridi)
        self.pencere_bilgi = KisaEtiket("")
        self.pencere_bilgi.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        self.pencere_bilgi.hide()
        kok.addWidget(self.pencere_bilgi)
        self._ses_ikon()
        self.sinif_ata("S")
        self._bos_goster()

    def _ikon_d(self, ad, ip):
        b = QPushButton()
        b.setProperty("tur", "hayalet")
        b.setProperty("ikonlu", "true")
        b.setFixedSize(36, 36)
        b.setCursor(Qt.PointingHandCursor)
        b.setIcon(ikon(ad, 18, T.YAZI))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(ip)
        b.setAccessibleName(ip)
        return b

    # ---------------------------------------------------------------- yerleşim
    def sinif_ata(self, sinif, genislik=None):
        """genislik verilirse (dar kip) kutu 16:9 olarak bu genişliğe uyar."""
        self._sinif = sinif
        if self.tam_aktif:
            return
        w, h = KUTU.get(sinif, KUTU["S"])
        if genislik:
            w = max(280, int(genislik)); h = round(w * 9 / 16)
        if (w, h) == (self.kutu.width(), self.kutu.height()) and self.kutu.minimumWidth() == w:
            return
        self.kutu.setFixedSize(w, h)
        self.ses_k.setFixedWidth(96 if sinif == "L" else 72)
        self.boy_cipi.move(w - self.boy_cipi.sizeHint().width() - 12, 12)

    def _boy_cipi(self, taslak: bool):
        self.boy_cipi.setText("9:16" if taslak else "16:9")
        self.boy_cipi.adjustSize()
        self.boy_cipi.move(self.kutu.width() - self.boy_cipi.width() - 12, 12)
        self.boy_cipi.raise_()
        self.boy_cipi.setVisible(self.yigin.currentWidget() is self.video)

    # ---------------------------------------------------------------- veri
    def ata(self, olay, d, motor=None):
        """Her yoklamada çağrılır: sekme kullanılabilirliği + durum paneli + dosya değişimi."""
        yeni_olay = self.olay is None or olay.olay_id != self.olay.olay_id
        if yeni_olay:
            self.birak()
            self.sekme = ""
            self._klip = ""
            self._an = None
            self.an_seridi.hide()
            self.klip_seridi.hide()
        self.olay, self.d, self.motor = olay, d, motor
        self._pencere_bilgisi_yaz()
        mevcut = {ad: self._dosya(ad) for ad, _, _ in SEKMELER}
        self._mevcut = mevcut
        ipuclari = {"kesit": f"Kesit iniyor: %{int(d.yuzde)}." if d.durum == "iniyor" else "Kesit henüz inmedi.",
                    "genis": "Geniş kesit yok.", "tepki": "Tepki anı, kesit inince bulunur.",
                    "taslak": "Taslak üretilemedi." if self._taslak_hata() else "Taslak, kesit inince hazırlanır."}
        for ad, _, _ in SEKMELER:
            self.sekmeler.etkin_ata(ad, bool(mevcut[ad]), ipuclari[ad])
        if not self._klip:
            if not self.sekme or (not mevcut.get(self.sekme) and self.sekme != "kesit"):
                bas = self._ilk_sekme if getattr(self, "_ilk_sekme", "") and mevcut.get(getattr(self, "_ilk_sekme", "")) else None
                self.sekme_sec(bas or next((a for a, _, _ in SEKMELER if mevcut[a]), "kesit"), sessiz=True)
            else:
                self._guncelle_kaynak()
        self._ilk_sekme = ""

    def ilk_sekme(self, ad: str):
        """Sayfa açılırken istenen sekme (dosya hazırsa)."""
        self._ilk_sekme = ad or ""

    def _taslak_hata(self):
        if self.d is None:
            return False
        t = self.d.dosyalar.get("taslak.mp4") or {}
        return isinstance(t, dict) and t.get("durum") == "hata"

    def _dosya(self, ad):
        from arayuz.kesit_depo import dosya_yolu
        ad_dosya = next(f for a, _, f in SEKMELER if a == ad)
        y = self.d.dosyalar.get(ad_dosya) if self.d is not None else None
        if isinstance(y, dict) and y.get("yol") and os.path.isfile(y["yol"]):
            return y["yol"]
        return dosya_yolu(self.olay, ad_dosya) if self.olay is not None else ""

    # ---------------------------------------------------------------- sekme / kaynak
    def sekme_sec(self, ad, sessiz=False):
        if self._klip:
            self.kesite_don(yukleme=False)
        degisti = ad != self.sekme
        self.sekme = ad
        self.sekmeler.sec(ad)
        if degisti:
            self.birak(durumu_koru=True)
            self._pencere_bilgisi_yaz()
        self._guncelle_kaynak()
        if not sessiz and degisti:
            self.sekme_degisti.emit(ad)

    def _isaretler_ata(self):
        d = self.d
        if d is None:
            return
        from arayuz.kesit_depo import varsayilan_pencere
        isr = (d.isaretler or {}).get(self.sekme) or {}
        olay_sn = self._olay_sn(self.sekme)
        an = self._an[1] if self._an and self._an[0] == self._dosya_adi(self.sekme) else 0
        if self.sekme == "tepki":
            self.cubuk.isaret_ata(0, 0)
        elif self.sekme == "taslak":
            self.cubuk.isaret_ata(isr.get("olay_sn") or 0, isr.get("tepki_sn") or 0, isr.get("bolumler"))
        else:
            self.cubuk.isaret_ata(olay_sn, isr.get("tepki_sn") or 0, an_sn=an)
        self._an_dugme_durumu()
        self._an_yaz(getattr(self, "_an_yeni", False))

    @staticmethod
    def _dosya_adi(sekme):
        return {"kesit": "kesit", "genis": "kesit_genis"}.get(sekme, "")

    def _olay_sn(self, sekme):
        """Sekmedeki dosyada olay (sıçrama) anının saniyesi."""
        if self.d is None or sekme not in ("kesit", "genis"):
            return 0
        from arayuz.kesit_depo import varsayilan_pencere
        isr = (self.d.isaretler or {}).get(sekme) or {}
        pen = varsayilan_pencere(self.d)
        return isr.get("olay_sn") or pen["genis" if sekme == "genis" else "kesit"]["once_sn"]

    # ---------------------------------------------------------------- "Asıl an burada"
    def _an_dugme_durumu(self):
        uygun = bool(self.oynat is not None and self._yol and not self._klip and self.sekme in ("kesit", "genis")
                     and self.oynat.duration() > 0)
        elle = bool(uygun and self.d is not None and getattr(self.d, "kaynak", "") == "elle")
        if elle:
            uygun = False
        self.b_an.setEnabled(uygun)
        if elle:
            self.b_an.setToolTip("Elle eklenen kesitte zaman bilgisi yok; bu olayda işaretlenemez.")
        elif uygun:
            self.b_an.setToolTip("Videoyu asıl anda durdur, bu düğmeye bas. Önerilen başlangıç payı bu işaretlerden hesaplanır.")
        else:
            self.b_an.setToolTip("Kesit ya da Geniş sekmesinde video yüklenince işaretleyebilirsin.")

    def _an_bas(self):
        if self.oynat is None or self.sekme not in ("kesit", "genis"):
            return
        self.an_istek.emit(self._dosya_adi(self.sekme), round(self.oynat.position() / 1000.0, 2))

    def an_ata(self, dosya, sn, yeni=False):
        """Servisten gelen işareti göster. yeni=True: az önce işaretlendi (onay metni)."""
        self._an = (dosya, float(sn)) if dosya and sn is not None else None
        self._an_yeni = bool(yeni)
        self._an_yaz(self._an_yeni)
        self._isaretler_ata()

    def an_temizle(self):
        self._an = None
        self.an_seridi.hide()
        self._isaretler_ata()

    def _an_yaz(self, yeni=False):
        if not self._an:
            self.an_seridi.hide()
            return
        dosya, sn = self._an
        sekme = "genis" if dosya == "kesit_genis" else "kesit"
        fark = self._olay_sn(sekme) - sn
        if abs(fark) < 0.5:
            goreli = "sıçrama anında"
        else:
            goreli = f"sıçramadan {abs(fark):.0f} sn " + ("önce" if fark > 0 else "sonra")
        yer = "" if sekme == self.sekme else (" (Geniş kesitte)" if sekme == "genis" else " (Kesitte)")
        self.an_et.setTam(f"{'İşaretlendi' if yeni else 'Asıl an'}: {sure_metni(sn * 1000)} — {goreli}{yer}")
        self.an_seridi.show()

    @staticmethod
    def _once_sonra(b, e):
        """Olaya göre başlangıç/bitiş sn (negatif = önce) → işarete göre önce/sonra."""
        def ifade(v, fiil):
            v = float(v)
            return f"olaydan {abs(v):.0f} sn {'önce' if v < 0 else 'sonra'} {fiil}"
        return f"{ifade(b, 'başlar')}, {ifade(e, 'biter')}"

    def _pencere_bilgisi_yaz(self):
        self._pencere_bilgisi_yaz_ic()
        if self.tam_aktif:                      # tam ekranda bilgi satırı geri gelmez (video bütün yüksekliği kullanır)
            self.pencere_bilgi.hide()

    def _pencere_bilgisi_yaz_ic(self):
        ps = getattr(self.d, "pencere_sonuc", None) or {}
        if self.sekme == "genis":
            g = (getattr(self.d, "pencere", None) or {}).get("genis") or {}
            try:
                o, s = float(g["once_sn"]), float(g["sonra_sn"])
            except (KeyError, TypeError, ValueError):
                self.pencere_bilgi.hide()
                return
            self.pencere_bilgi.setTam(f"Geniş: olaydan {o:.0f} sn önce – {s:.0f} sn sonra")
            self.pencere_bilgi.show()
            return
        neden = ps.get("bitis_nedeni")
        ref = {"tepki": ps.get("tepki_an_sn"), "chat_normal": ps.get("chat_normal_an_sn")}.get(neden or "")
        try:
            pay = round(float(ps["kesit_bitis_sn"]) - float(ref)) if ref is not None else None
        except (KeyError, TypeError, ValueError):
            pay = None
        ad = {"tepki": "tepki", "chat_normal": "chat normale döndü", "yedek": "yedek süre"}.get(neden or "")
        if not neden:
            self.pencere_bilgi.hide()
            return
        if neden == "chat_donmedi":
            self.pencere_bilgi.setTam("Bitiş: chat hâlâ yoğundu, en uzun kesit alındı")
            self.pencere_bilgi.show()
            return
        if ad and pay is not None:
            metin = f"Bitiş: {ad} + {int(pay)} sn"
        else:
            metin = {"min_sure": "Bitiş: en az süreye tamamlandı", "max_sure": "Bitiş: en çok süreye kısaltıldı"}.get(neden, f"Bitiş: {ad or neden}")
        b, e = ps.get("kesit_baslangic_sn"), ps.get("kesit_bitis_sn")
        if b is not None and e is not None:
            try:
                metin += " · kesit " + self._once_sonra(b, e)
            except (TypeError, ValueError):
                pass
        self.pencere_bilgi.setTam(metin)
        self.pencere_bilgi.show()

    def _guncelle_kaynak(self):
        if self._klip:
            return
        yol = self._mevcut.get(self.sekme, "") if getattr(self, "_mevcut", None) else ""
        if yol:
            try:
                mt = os.stat(yol).st_mtime_ns
            except OSError:
                mt = 0
            if yol != self._yol or mt != self._mtime:
                self._kaynak(yol, mt)
            self._isaretler_ata()
            return
        self.birak(durumu_koru=True)
        self._durum_goster()

    def _kaynak(self, yol, mt):
        konum = 0
        if self.oynat is not None and yol == self._yol:       # dosya yeniden yazıldı: aynı yerden, duraklı devam
            konum = self.oynat.position()
        if self.oynat is None:
            self._hata_goster(yol)
            return
        self._yol, self._mtime = yol, mt
        self._hata_yol = ""
        self._yuklendi = False
        self.yigin.setCurrentWidget(self.video)
        self._boy_cipi(self.sekme == "taslak")
        self.oynat.setSource(QUrl.fromLocalFile(yol))
        self.oynat.pause()
        if konum:
            self.oynat.setPosition(konum)

    def birak(self, durumu_koru=False):
        """Dosyayı bırak (kilit/çökme olmasın): durdur + kaynağı boşalt."""
        if self.oynat is not None:
            try:
                self.oynat.stop()
                self.oynat.setSource(QUrl())
            except RuntimeError:
                pass
        self._yol, self._mtime = "", 0
        if self.video is not None and self.yigin.currentWidget() is self.video and not durumu_koru:
            self.yigin.setCurrentWidget(self.panel)
        self.cubuk.ata(0, 0)
        self.sure_et.setText("0:00 / 0:00")
        self.b_oynat.setIcon(ikon("play", 18, T.YAZI))

    def dosya_kontrol(self):
        """Yoklamada çağrılır: dosya değişti/silindi mi."""
        if self._klip or not self._yol:
            return
        try:
            mt = os.stat(self._yol).st_mtime_ns
        except OSError:
            self.birak(durumu_koru=True)
            self._durum_goster()
            return
        if mt != self._mtime:
            self._kaynak(self._yol, mt)

    # ---------------------------------------------------------------- durum paneli
    def _bos_goster(self):
        self.panel.goster("clapperboard", T.YAZI3, "Kesit henüz inmedi.")
        self.yigin.setCurrentWidget(self.panel)

    def _durum_goster(self):
        self.boy_cipi.hide()
        d, m = self.d, self.motor
        if d is None:
            return self._bos_goster()
        s = d.durum
        if self._hata_yol:
            return
        mevcut_baska = any(self._mevcut.values()) if getattr(self, "_mevcut", None) else False
        if self.sekme != "kesit" and mevcut_baska:
            txt = {"genis": "Geniş kesit yok.", "tepki": "Tepki anı, kesit inince bulunur.", "taslak": "Taslak, kesit inince hazırlanır."}[self.sekme]
            self.panel.goster("clapperboard", T.YAZI3, txt)
        elif s == "kuyrukta":
            self.panel.goster("clapperboard", T.YAZI3, f"Kesit sırada bekliyor ({d.sira}. sıra)." if d.sira else "Kesit sırada bekliyor.")
        elif s == "iniyor":
            self.panel.goster("clapperboard", T.YAZI3, f"Kesit iniyor… %{int(d.yuzde)}", yuzde=d.yuzde)
        elif s == "isleniyor":
            self.panel.goster("clapperboard", T.YAZI3, "Kesit hazırlanıyor…")
        elif s == "basarisiz":
            self.panel.goster("x-circle", T.HATA_CERCEVE, f"Kesit alınamadı: {d.hata_kisa or 'Beklenmeyen hata'}.", d.hata if d.hata != d.hata_kisa else "",
                              dugmeler=[("tekrar", "Tekrar Dene", "birincil"), ("elle", "Elle Kesit Ekle", "ikincil")])
        elif s == "vod_bekleniyor":
            self.panel.goster("hourglass", T.BILGI, "Yayın henüz kaydedilmedi.", "Kayıt hazır olunca otomatik denenir.",
                              dugmeler=[("tekrar", "Tekrar Dene", "ikincil"), ("elle", "Elle Kesit Ekle", "ikincil")])
        elif s == "engel":
            from arayuz.ortak.kesit import saat_dk
            self.panel.goster("shield-alert", T.UYARI, f"Kick engelledi, {saat_dk(d.engel_bitis or getattr(m, 'engel_bitis', 0))}'te yeniden denenecek.")
        elif s == "duraklatildi":
            self.panel.goster("pause", T.UYARI, "Otomatik kesit duraklatıldı.", dugmeler=[("devam", "Devam Et", "birincil")])
        elif s == "hazir":
            self.panel.goster("alert-circle", T.UYARI, "Bu dosya bulunamadı.", dugmeler=[("yeniden_al", "Yeniden al", "ikincil")])
        else:
            self.panel.goster("clapperboard", T.YAZI3, "Bu olay için kesit alınmadı.",
                              dugmeler=[("al", "Kesiti Al", "birincil"), ("elle", "Elle Kesit Ekle", "ikincil")])
        self.yigin.setCurrentWidget(self.panel)

    def _hata_goster(self, yol):
        self._hata_yol = yol
        self.boy_cipi.hide()
        self.panel.goster("alert-triangle", T.UYARI, "Bu video uygulamada oynatılamadı.", "",
                          dugmeler=[("varsayilan", "Varsayılan Oynatıcıda Aç", "ikincil")])
        self.yigin.setCurrentWidget(self.panel)

    def _panel_istek(self, ad):
        if ad == "varsayilan":
            y = self._hata_yol or self._yol or self._klip
            if y:
                from arayuz.ortak.sistem import varsayilan_ile_ac
                varsayilan_ile_ac(y)
            return
        self.istek.emit(ad)

    # ---------------------------------------------------------------- oynatma
    def _medya_durumu(self, st):
        if self.oynat is None:
            return
        if st == QMediaPlayer.MediaStatus.InvalidMedia:
            self._hata_goster(self._yol or self._klip)

    def _hata(self, kod, metin=""):
        if kod != QMediaPlayer.Error.NoError and (self._yol or self._klip):
            self._hata_goster(self._yol or self._klip)

    def _konum(self, ms):
        self.cubuk.ata(self.oynat.duration(), ms)
        self.sure_et.setText(f"{sure_metni(ms)} / {sure_metni(self.oynat.duration())}")

    def _sure(self, ms):
        self._an_dugme_durumu()
        self.cubuk.ata(ms, self.oynat.position())
        self.sure_et.setText(f"{sure_metni(self.oynat.position())} / {sure_metni(ms)}")

    def _durum_degisti(self, st):
        oyn = st == QMediaPlayer.PlaybackState.PlayingState
        self.b_oynat.setIcon(ikon("pause" if oyn else "play", 18, T.YAZI))
        self.b_oynat.setToolTip("Duraklat" if oyn else "Oynat")

    def oynat_duraklat(self):
        if self.oynat is None or not (self._yol or self._klip):
            return
        if self.oynat.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.oynat.pause()
        else:
            if self.oynat.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.oynat.setPosition(0)
            self.oynat.play()

    def sar(self, ms):
        if self.oynat is not None and (self._yol or self._klip):
            self.oynat.setPosition(int(ms))

    def ileri_geri(self, sn):
        if self.oynat is not None and (self._yol or self._klip):
            self.oynat.setPosition(max(0, min(self.oynat.duration(), self.oynat.position() + int(sn * 1000))))

    def ses_degistir(self, delta):
        self.ses_k.setValue(max(0, min(100, self.ses_k.value() + delta)))

    def _ses_degisti(self, v):
        if self.oynat is None:
            return
        self.ses.setVolume(v / 100)
        _ayar().setValue("oynatici/ses", v)
        if v > 0 and self._sessiz:
            self.sessiz_degistir()
        self._ses_ikon()

    def sessiz_degistir(self):
        if self.oynat is None:
            return
        self._sessiz = not self._sessiz
        self.ses.setMuted(self._sessiz)
        _ayar().setValue("oynatici/sessiz", "true" if self._sessiz else "false")
        self._ses_ikon()

    def _ses_ikon(self):
        s = self._sessiz or self.ses_k.value() == 0
        self.b_ses.setIcon(ikon("volume-off" if s else "volume-2", 18, T.YAZI))
        self.b_ses.setToolTip("Sesi aç" if s else "Sessiz")

    # ---------------------------------------------------------------- tam ekran (ortak/tam_ekran.py: ana pencere tam ekran olur,
    # video widget'ı ASLA yeniden ebeveynlenmez / setFullScreen çağrılmaz -> Wayland wl_subsurface çökmesi olmaz)
    @property
    def tam_aktif(self) -> bool:
        return self._tam is not None and self._tam.aktif

    def _tam_kur(self):
        if self._tam is None and self.video is not None:
            pen = self.window()
            if pen is None or pen is self:
                return None
            self._tam = TamEkran(pen, self.video, gizlenecekler=self._tam_gizle)
            self._tam.degisti.connect(self._tam_degisti)
        return self._tam

    def _tam_gizle(self):
        return [self.sekmeler, self.klip_seridi, self.an_seridi, self.pencere_bilgi]

    def tam_ekran(self):
        if self.video is None or self.yigin.currentWidget() is not self.video:
            if not self.tam_aktif:
                return
        t = self._tam_kur()
        if t is None:
            return
        try:
            if t.aktif:
                t.kapat()
                return
            # kutu sabit boyutlu + ortalamalı: tam ekranda serbest bırak (çıkışta _tam_degisti geri verir)
            self._kutu_kayit = (self.kutu.minimumSize(), self.kutu.maximumSize())
            self.kutu.setMinimumSize(0, 0)
            self.kutu.setMaximumSize(16777215, 16777215)
            self.layout().setAlignment(self.kutu, Qt.Alignment())
            self._an_kontrole_tasi(True)          # "Asıl an burada" ince kontrol çubuğuna girer (üstte ayrı şerit kalmaz: video daha yüksek)
            if t.ac():
                for w in (self.kontrol, self.b_an):       # oynat/ilerleme/"Asıl an burada" tam ekranda alt şerit olarak kalır
                    w.show()
            else:
                self._tam_degisti(False)
        except Exception:      # noqa — hiçbir koşulda uygulama kapanmasın
            log.exception("oynatıcı tam ekran hatası")
            try:
                t.kapat()
            except Exception:
                pass
            self._tam_degisti(False)

    def _an_kontrole_tasi(self, tam: bool):
        """b_an aynı ebeveynde (Oynatici) kalır; yalnız hangi yerleşimde durduğu değişir (video widget'ına dokunulmaz)."""
        try:
            kl = self.kontrol.layout()
            if tam and kl.indexOf(self.b_an) < 0:
                self._ust.removeWidget(self.b_an); kl.insertWidget(kl.indexOf(self.b_tam), self.b_an)
            elif not tam and self._ust.indexOf(self.b_an) < 0:
                kl.removeWidget(self.b_an); self._ust.addWidget(self.b_an)
        except RuntimeError:
            pass

    def _tam_degisti(self, acik: bool):
        if not acik:
            self._an_kontrole_tasi(False)
            try:
                mn, mx = getattr(self, "_kutu_kayit", (None, None))
                if mn is not None:
                    self.kutu.setMinimumSize(mn)
                    self.kutu.setMaximumSize(mx)
                self.layout().setAlignment(self.kutu, Qt.AlignHCenter)
                self.sinif_ata(self._sinif)
            except RuntimeError:
                pass
        self.tam_degisti.emit(bool(acik))

    def eventFilter(self, o, e):
        if o is self.video:
            if e.type() == e.Type.MouseButtonDblClick:
                self.tam_ekran()
                return True
            if e.type() == e.Type.KeyPress:
                k = e.key()
                if k == Qt.Key_Space:
                    self.oynat_duraklat()
                    return True
                if k == Qt.Key_F:
                    self.tam_ekran()
                    return True
                if k == Qt.Key_Left:
                    self.ileri_geri(-5)
                    return True
                if k == Qt.Key_Right:
                    self.ileri_geri(5)
                    return True
            if e.type() == e.Type.MouseButtonRelease:
                self.oynat_duraklat()
        return super().eventFilter(o, e)

    # ---------------------------------------------------------------- klip
    def klip_oynat(self, yol: str, baslik: str):
        """İzleyici klibini aynı oynatıcıda çalar; sekmeler seçimsiz kalır."""
        if self.oynat is None or not os.path.isfile(yol):
            return
        self.birak(durumu_koru=True)
        self._klip, self._klip_baslik = yol, baslik
        self.sekmeler.sec("")
        self.klip_et.setTam("Oynatılıyor: " + baslik)
        self.klip_seridi.show()
        self.yigin.setCurrentWidget(self.video)
        self._boy_cipi(False)
        self.cubuk.isaret_ata()
        self.oynat.setSource(QUrl.fromLocalFile(yol))
        self.oynat.play()

    def kesite_don(self, yukleme=True):
        if not self._klip:
            return
        self.oynat.stop()
        self.oynat.setSource(QUrl())
        self._klip = ""
        self.klip_seridi.hide()
        self.sekmeler.sec(self.sekme)
        if yukleme:
            self._yol, self._mtime = "", 0
            self._guncelle_kaynak()

    def kapat(self):
        """Sayfa gizlenirken: durdur ve dosyayı bırak."""
        if self._tam is not None:
            self._tam.kapat()
        self._klip = ""
        self.klip_seridi.hide()
        self.birak()
        self.sekme = ""
