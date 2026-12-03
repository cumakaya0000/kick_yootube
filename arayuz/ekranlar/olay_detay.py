"""Olay Detay sayfası (tasarım §7). pencere.py: OlayDetaySayfasi(depo, pencere); ac(olay=Olay | tarih=, no=)."""
from __future__ import annotations

import re
from pathlib import Path


import shiboken6
from PySide6.QtCore import (QAbstractListModel, QModelIndex, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFontMetrics, QKeySequence, QPainter, QPen, QPixmap, QShortcut,
                           QGuiApplication)
from PySide6.QtWidgets import (QDialog, QAbstractButton, QApplication, QAbstractItemView, QPlainTextEdit, QSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListView,
                               QMenu, QPushButton, QSizePolicy, QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget)

from arayuz import depo_f2 as D
from arayuz import kesit_depo as KD
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import ChatSatiri
from arayuz.ortak.bilesenler2 import (AkisDuzeni, EmoteliSatir, BosDurum, Cip, DosyaDurumu, Dugme, HataPaneli, Iskelet, KisaEtiket, Onay,
                                      SebepDiyalogu, avatar_pixmap, dugme_kilitle, etiket, ikon_dugme, metin_temiz, panoya,
                                      temizle)

from arayuz.ortak.ikon import ikon, piksel
from arayuz.ortak.kartlar import Sayfa
from arayuz.ortak.kesit import KesitCipi
from arayuz.ortak.kesit_kartlari import KesitDurumKarti, KlipListesi, PencereDiyalogu
from arayuz.ortak.oynatici import Oynatici
from arayuz.ekranlar.olay_detay_v3 import DosyaSeridi, NedenOlayKarti, YouTubeHazirla
from arayuz.ekranlar.oto_edit_bolumu import OtoEditBolumu

YOKLA_MS = 2000
_E_RE = re.compile(r"\be:(\w+)")


def _grup_anahtari(icerik: str) -> str:
    try:
        return _E_RE.sub(r":\1:", D.sv._anahtar(icerik))
    except Exception:       # noqa
        return (icerik or "").strip().lower()


class _Bolum(QFrame):
    """Başlıklı kart: baslik + (isteğe bağlı) sağ widget; içerik `govde` (QVBoxLayout)."""

    def __init__(self, baslik, sag=None, ic=16):
        super().__init__()
        self.setObjectName("Kart")
        kok = QVBoxLayout(self)
        kok.setContentsMargins(ic, 14, ic, ic)
        kok.setSpacing(12)
        ust = QHBoxLayout()
        ust.setSpacing(8)
        self.baslik = QLabel(baslik)
        self.baslik.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        ust.addWidget(self.baslik)
        ust.addStretch()
        self.sag = ust
        if sag is not None:
            ust.addWidget(sag)
        kok.addLayout(ust)
        self.govde = QVBoxLayout()
        self.govde.setSpacing(8)
        kok.addLayout(self.govde)


# --------------------------------------------------------------------------- chat listesi
class _ChatModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.l = []

    def rowCount(self, p=QModelIndex()):
        return len(self.l)

    def data(self, idx, rol=Qt.DisplayRole):
        if rol == Qt.UserRole and 0 <= idx.row() < len(self.l):
            return self.l[idx.row()]

    def sifirla(self, l):
        self.beginResetModel()
        self.l = l
        self.endResetModel()


class _ChatTemsilci(QStyledItemDelegate):
    OLAY_H = 36

    def __init__(self, liste):
        super().__init__(liste)
        self.liste = liste
        self._c = {}
        self.heat: dict = {}
        self.heat_max = 1
        self.isaretli: dict = {}
        self.vurgu = lambda m: False          # noqa
        self.yayinci = None

    def _duz(self, msg, w):
        k = (msg.mesaj_id, w)
        d = self._c.get(k)
        if d is None:
            if len(self._c) > 12000:
                self._c.clear()
            d = self._c[k] = ChatSatiri.duzenle(msg, w)
        return d

    def sizeHint(self, opt, idx):
        v = idx.data(Qt.UserRole)
        w = self.liste.viewport().width()
        if v is None:
            return QSize(10, 26)
        if v[0] == "olay":
            return QSize(w, self.OLAY_H)
        h, _ = self._duz(v[1], w - 8)
        return QSize(w, int(h))

    def paint(self, p, opt, idx):
        v = idx.data(Qt.UserRole)
        if v is None:
            return
        r = opt.rect
        if v[0] == "olay":
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(r, QColor(T.MARKA_SOLUK and self._rgba(T.MARKA_SOLUK)))
            yc = r.center().y()
            f = T.font(11, 700)
            p.setFont(f)
            metin = f"OLAY ANI  {v[1]}"
            tw = QFontMetrics(f).horizontalAdvance(metin) + 24
            cx = r.center().x()
            p.setPen(QPen(QColor(T.MARKA), 1))
            p.drawLine(r.left() + 12, yc, int(cx - tw / 2), yc)
            p.drawLine(int(cx + tw / 2), yc, r.right() - 12, yc)
            p.setPen(QColor(T.MARKA_YAZI))
            p.drawText(QRect(int(cx - tw / 2), r.top(), int(tw), r.height()), Qt.AlignCenter, metin)
            p.restore()
            return
        msg = v[1]
        _, ops = self._duz(msg, r.width() - 8)
        p.save()
        # ısı çubuğu (yoğun saniyeler)
        c = self.heat.get(int(msg.zaman), 0)
        if c:
            a = min(1.0, c / max(self.heat_max, 1))
            col = QColor(T.SARI)
            col.setAlphaF(0.25 + 0.7 * a)
            p.fillRect(QRect(r.left(), r.top(), 3, r.height()), col)
        isaret = self.isaretli.get(msg.mesaj_id)
        if isaret:
            p.fillRect(r.adjusted(3, 0, 0, 0), self._rgba(T.UYARI_SOLUK))
        if self.vurgu(msg):
            col = QColor(T.SARI)
            col.setAlphaF(0.16)
            p.fillRect(r.adjusted(3, 0, 0, 0), col)
        yay = any(getattr(x, "tip", "") == "broadcaster" for x in (msg.rozetler or [])) or (
            self.yayinci and msg.nick.lower() == self.yayinci.lower())
        ChatSatiri.ciz(p, r.adjusted(8, 0, 0, 0), msg, ops, self.liste.hover_satir == idx.row(), bool(yay))
        if isaret:
            f = T.font(11, 700)
            p.setFont(f)
            m = f"⚠ {isaret}"
            tw = QFontMetrics(f).horizontalAdvance(m) + 16
            kutu = QRectF(r.right() - tw - 8, r.top() + 4, tw, 18)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(T.UYARI), 1))
            p.setBrush(QColor(T.ZEMIN))
            p.drawRoundedRect(kutu, 9, 9)
            p.setPen(QColor(T.UYARI))
            p.drawText(kutu, Qt.AlignCenter, m)
        p.restore()

    @staticmethod
    def _rgba(s):
        a = [x.strip() for x in s[s.index("(") + 1:s.rindex(")")].split(",")]
        return QColor(int(a[0]), int(a[1]), int(a[2]), int(a[3]))


class _ChatListeGor(QListView):
    hover_satir = -1

    def mouseMoveEvent(self, e):
        i = self.indexAt(e.position().toPoint()).row()
        if i != self.hover_satir:
            self.hover_satir = i
            self.viewport().update()
        super().mouseMoveEvent(e)

    _son_gen = -1
    _kirli = False

    def resizeEvent(self, e):
        """Satır yükseklikleri genişliğe bağlı: yalnız GENİŞLİK değişince, görünürken ve art arda boyutlarda tek sefer (60 ms)
        yeniden yerleştirilir. Önbellek anahtarı genişliği içerdiği için temizlenmez (aynı genişliğe dönünce ölçüm tekrarlanmaz)."""
        super().resizeEvent(e)
        w = self.viewport().width()
        if w == self._son_gen:
            return
        self._son_gen = w
        if not self.isVisible():
            self._kirli = True            # tam ekranda / sekme gizliyken ölçme yok; görününce yapılır
            return
        if not hasattr(self, "_yer_t"):
            self._yer_t = QTimer(self); self._yer_t.setSingleShot(True); self._yer_t.setInterval(60); self._yer_t.timeout.connect(self.doItemsLayout)
        self._yer_t.start()

    def showEvent(self, e):
        super().showEvent(e)
        if self._kirli:
            self._kirli = False
            QTimer.singleShot(0, self.doItemsLayout)

    def leaveEvent(self, e):
        self.hover_satir = -1
        self.viewport().update()
        super().leaveEvent(e)


class ChatBolumu(QFrame):
    """Olay ±60 sn chat'i, salt okunur; olay anı çizgisi, ısı çubuğu, işaretli mesaj çipi, arama."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        kok = QVBoxLayout(self)
        kok.setContentsMargins(0, 0, 0, 0)
        kok.setSpacing(0)
        ust = QHBoxLayout()
        ust.setContentsMargins(16, 12, 16, 12)
        ust.setSpacing(8)
        b = QLabel("Chat (olay ±60 sn)")
        b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        ust.addWidget(b)
        self.ara = QLineEdit()
        self.ara.setPlaceholderText("Bu pencerede ara")
        self.ara.setMinimumWidth(90)
        self.ara.setMaximumWidth(220)
        self.ara.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.ara.setClearButtonEnabled(True)
        self.ara.addAction(ikon("search", 16, T.YAZI3), QLineEdit.LeadingPosition)
        self.ara.textChanged.connect(self._ara)
        ust.addWidget(self.ara, 1)
        self.git = Dugme("Olay anına git", "ikincil", "zap", 36)
        self.git.clicked.connect(self.olaya_git)
        ust.addWidget(dugme_kilitle(self.git))
        kok.addLayout(ust)
        ay = QFrame()
        ay.setFixedHeight(1)
        ay.setStyleSheet(f"background:{T.CIZGI};")
        kok.addWidget(ay)
        self.model = _ChatModel()
        self.liste = _ChatListeGor()
        self.liste.setModel(self.model)
        self.td = _ChatTemsilci(self.liste)
        self.liste.setItemDelegate(self.td)
        self.liste.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.liste.setSelectionMode(QAbstractItemView.NoSelection)
        self.liste.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.liste.setFrameShape(QFrame.NoFrame)
        self.liste.setMouseTracking(True)
        self.liste.setContextMenuPolicy(Qt.CustomContextMenu)
        self.liste.customContextMenuRequested.connect(self._menu)
        self.liste.setUniformItemSizes(False)
        kok.addWidget(self.liste, 1)
        self.alt = QLabel("")
        self.alt.setContentsMargins(16, 8, 16, 8)
        self.alt.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent; border-top:1px solid {T.CIZGI};")
        kok.addWidget(self.alt)
        self.bos = QLabel("", self.liste.viewport())
        self.bos.setAlignment(Qt.AlignCenter)
        self.bos.setWordWrap(True)
        self.bos.setStyleSheet(f"color:{T.YAZI2}; padding:24px; {T.tip_qss('govde')}")
        self.bos.hide()
        self._olay_satir = 0
        self._ara_metin = ""
        self._grup_vurgu = None
        self.td.vurgu = self._vurgulu_mu
        self.mesajlar = []
        self.setMinimumHeight(420)

    def yukleniyor(self):
        self.model.sifirla([])
        self.bos.setText("Chat yükleniyor…")
        self._bos_yerlestir(True)

    def _bos_yerlestir(self, goster):
        self.bos.setGeometry(0, 0, self.liste.viewport().width(), self.liste.viewport().height())
        self.bos.setVisible(goster)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.td._c.clear()
        self.liste.doItemsLayout()
        self._bos_yerlestir(self.bos.isVisible())

    def hata(self, metin):
        self.model.sifirla([])
        self.bos.setText(metin)
        self._bos_yerlestir(True)

    def doldur(self, mesajlar, olay_an, olay_saat, isaretli, yayinci):
        self.mesajlar = list(mesajlar)
        satirlar, eklendi = [], False
        heat = {}
        for m in self.mesajlar:
            heat[int(m.zaman)] = heat.get(int(m.zaman), 0) + 1
            if not eklendi and m.zaman >= olay_an:
                satirlar.append(("olay", olay_saat))
                eklendi = True
            satirlar.append(("msg", m))
        if not eklendi:
            satirlar.append(("olay", olay_saat))
        self.td.heat, self.td.heat_max = heat, max(heat.values()) if heat else 1
        self.td.isaretli, self.td.yayinci = isaretli, yayinci
        self.model.sifirla(satirlar)
        self._olay_satir = next((i for i, s in enumerate(satirlar) if s[0] == "olay"), 0)
        n = len(self.mesajlar)
        self.bos.setText("Bu aralıkta chat mesajı kaydedilmemiş." if n == 0 else "")
        self._bos_yerlestir(n == 0)
        self.alt.setText(f"{B.sayi(n)} mesaj" + (f" · {len(isaretli)} işaretli (küfür / kişisel bilgi)" if isaretli else ""))
        QTimer.singleShot(50, self.olaya_git)

    def olaya_git(self):
        idx = self.model.index(self._olay_satir)
        if idx.isValid():
            self.liste.scrollTo(idx, QAbstractItemView.PositionAtCenter)

    def _vurgulu_mu(self, m) -> bool:
        if self._grup_vurgu is not None:
            return _grup_anahtari(m.icerik) == self._grup_vurgu
        t = self._ara_metin
        return bool(t) and (t in (m.icerik or "").lower() or t in m.nick.lower())

    def _ara(self, t):
        self._ara_metin = t.strip().lower()
        self._grup_vurgu = None
        self.liste.viewport().update()
        if self._ara_metin:
            sayi = sum(1 for m in self.mesajlar if self._vurgulu_mu(m))
            self.alt.setText(f"{B.sayi(sayi)} eşleşme · {B.sayi(len(self.mesajlar))} mesaj")
            for i, s in enumerate(self.model.l):
                if s[0] == "msg" and self._vurgulu_mu(s[1]):
                    self.liste.scrollTo(self.model.index(i), QAbstractItemView.PositionAtCenter)
                    break

    def grup_vurgula(self, anahtar):
        self._grup_vurgu = anahtar
        self.ara.blockSignals(True)
        self.ara.clear()
        self.ara.blockSignals(False)
        self._ara_metin = ""
        self.liste.viewport().update()
        if anahtar is not None:
            for i, s in enumerate(self.model.l):
                if s[0] == "msg" and self._vurgulu_mu(s[1]):
                    self.liste.scrollTo(self.model.index(i), QAbstractItemView.PositionAtCenter)
                    break

    def odak_ara(self):
        self.ara.setFocus()
        self.ara.selectAll()

    def _menu(self, pos):
        idx = self.liste.indexAt(pos)
        v = idx.data(Qt.UserRole) if idx.isValid() else None
        if not v or v[0] != "msg":
            return
        m = v[1]
        menu = QMenu(self)
        a1 = menu.addAction("Nick'i kopyala")
        a2 = menu.addAction("Mesajı kopyala")
        s = menu.exec(self.liste.viewport().mapToGlobal(pos))
        if s == a1:
            panoya(m.nick)
        elif s == a2:
            panoya(m.icerik or "")


# --------------------------------------------------------------------------- en çok yazılanlar
class _EnCokSatiri(QFrame):
    secildi = Signal(object)

    def __init__(self, sira, e, en_cok):
        super().__init__()
        self.e = e
        self.setObjectName("EnCokSatiri")
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"QFrame#EnCokSatiri {{ background:transparent; border-radius:{T.R_GIRIS}px; }}"
                           f"QFrame#EnCokSatiri:hover {{ background:{T.HOVER}; }}")
        kok = QVBoxLayout(self)
        kok.setContentsMargins(8, 6, 8, 6)
        kok.setSpacing(4)
        ust = QHBoxLayout()
        ust.setSpacing(10)
        r = QLabel(str(sira))
        r.setFixedWidth(20)
        r.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI3};")
        ust.addWidget(r)
        m = EmoteliSatir(e.metin, 14)
        ust.addWidget(m, 1)
        if getattr(e, "farkli_kisi", 0):
            k = QLabel(f"{B.sayi(e.farkli_kisi)} kişi")
            k.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
            ust.addWidget(k)
        a = QLabel(f"×{B.sayi(e.adet)}")
        a.setMinimumWidth(QFontMetrics(T.tip("mono")).horizontalAdvance("×9.999") + 4)
        a.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        a.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI};")
        ust.addWidget(a)
        kok.addLayout(ust)
        self.cubuk = QFrame()
        self.cubuk.setFixedHeight(4)
        self.cubuk.setStyleSheet(f"background:{T.CIZGI}; border-radius:2px;")
        self._dolu = QFrame(self.cubuk)
        self._dolu.setStyleSheet(f"background:{T.SARI}; border-radius:2px;")
        self._oran = e.adet / max(en_cok, 1)
        kok.addWidget(self.cubuk)
        self.ornek = None
        if getattr(e, "ornekler", None):
            self.ornek = QWidget()
            ov = QVBoxLayout(self.ornek)
            ov.setContentsMargins(30, 0, 0, 0)
            ov.setSpacing(3)
            for x in e.ornekler[:3]:
                ov.addWidget(EmoteliSatir(x, 12, T.YAZI2, kalin=False))
            self.ornek.hide()
            kok.addWidget(self.ornek)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._dolu.setGeometry(0, 0, max(4, int(self.cubuk.width() * self._oran)), 4)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            if self.ornek:
                self.ornek.setVisible(not self.ornek.isVisible())
            self.secildi.emit(self.e)
        super().mouseReleaseEvent(ev)


# --------------------------------------------------------------------------- yorum görselleri
class YorumKutu(QWidget):
    tekYenile = Signal(int)

    def __init__(self, yol, sira=1):
        super().__init__()
        self.yol = yol
        self.sira = sira
        self.pm = QPixmap(yol)
        self._hover = False
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(f"{Path(yol).name} — tıkla: büyüt")
        self.kop = ikon_dugme("copy", "Yolu kopyala", "ikincil", 32)
        self.kop.setParent(self)
        self.kop.clicked.connect(lambda: panoya(self.yol))
        self.kop.hide()
        self.shuf = ikon_dugme("shuffle", "Sadece bunu değiştir", "ikincil", 32)
        self.shuf.setParent(self)
        self.shuf.clicked.connect(lambda: self.tekYenile.emit(self.sira))
        self.shuf.hide()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(40, int(w * 5 / 16))

    def resizeEvent(self, e):
        self.setFixedHeight(self.heightForWidth(self.width()))
        self.kop.move(self.width() - 38, 6)
        self.shuf.move(self.width() - 74, 6)

    def enterEvent(self, e):
        self._hover = True
        self.kop.show()
        self.shuf.show()
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.kop.hide()
        self.shuf.hide()
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and not self.kop.geometry().contains(e.position().toPoint()) and not self.shuf.geometry().contains(e.position().toPoint()):
            D.dosya_ac(self.yol)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        # dama zemin (şeffaflık görünsün)
        from PySide6.QtGui import QPainterPath
        yol = QPainterPath()
        yol.addRoundedRect(r, T.R_KUCUK, T.R_KUCUK)
        p.setClipPath(yol)
        k = 10
        a, b = QColor("#1E262E"), QColor("#2A343E")
        for y in range(0, self.height() + k, k):
            for x in range(0, self.width() + k, k):
                p.fillRect(x, y, k, k, a if ((x // k) + (y // k)) % 2 == 0 else b)
        if not self.pm.isNull():
            hedef = QRectF(self.rect()).adjusted(6, 4, -6, -4)
            s = self.pm.size().scaled(int(hedef.width()), int(hedef.height()), Qt.KeepAspectRatio)
            p.drawPixmap(QRectF(hedef.center().x() - s.width() / 2, hedef.center().y() - s.height() / 2, s.width(), s.height()),
                         self.pm, QRectF(self.pm.rect()))
        if self._hover:
            p.fillRect(self.rect(), QColor(0, 0, 0, 90))
            p.setClipping(False)
            p.setFont(T.font(12, 700))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(QRect(10, self.height() - 26, 120, 20), Qt.AlignVCenter, "Büyüt")
        p.setClipping(False)
        p.setPen(QPen(QColor(T.YAZI3 if self._hover else T.CIZGI_GUCLU), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, T.R_KUCUK, T.R_KUCUK)


class YorumBolumu(_Bolum):
    yenileIstegi = Signal()
    tekYenileIstegi = Signal(int)

    def __init__(self):
        self.yenile_d = Dugme("Yeniden seç", "ikincil", "shuffle", 36)
        super().__init__("Yorum görselleri", dugme_kilitle(self.yenile_d))
        self.yenile_d.clicked.connect(self.yenileIstegi.emit)
        self.izgara_w = QWidget()
        self.izgara = QGridLayout(self.izgara_w)
        self.izgara.setContentsMargins(0, 0, 0, 0)
        self.izgara.setSpacing(8)
        self.govde.addWidget(self.izgara_w)
        self.bos = BosDurum("images", "Yorum görseli henüz yok.", "Olay klasörü hazırlanırken burada görünür.")
        self.govde.addWidget(self.bos)
        self.not_ = QLabel("")
        self.not_.setWordWrap(True)
        self.not_.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        self.govde.addWidget(self.not_)

    def ata(self, yollar, maskeli=True):
        temizle(self.izgara)
        self.bos.setVisible(not yollar)
        self.izgara_w.setVisible(bool(yollar))
        for i, y in enumerate(yollar):
            k = YorumKutu(y, i + 1)
            k.tekYenile.connect(self.tekYenileIstegi.emit)
            self.izgara.addWidget(k, i // 4, i % 4)
        for c in range(4):
            self.izgara.setColumnStretch(c, 1)
        self.not_.setText(f"{len(yollar)} görsel · nick {'maskeli (k***23)' if maskeli else 'gerçek'} · "
                          f"küfür ve kişisel bilgi içerenler listede yok." if yollar else "")


# --------------------------------------------------------------------------- kesit bırakma alanı
class KesitBirakAlani(QFrame):
    dosyaSecildi = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self._ustte = False
        self.setFixedHeight(96)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 0, 16, 0)
        h.setSpacing(12)
        h.addStretch()
        self.ik = QLabel()
        self.ik.setPixmap(piksel("upload", 24, T.YAZI2))
        self.ik.setStyleSheet("background:transparent;")
        h.addWidget(self.ik)
        kol = QVBoxLayout()
        kol.setSpacing(2)
        self.yazi = QLabel("Klibi buraya sürükle ya da")
        self.yazi.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent;")
        kol.addStretch()
        kol.addWidget(self.yazi)
        self.hata = QLabel("")
        self.hata.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_CERCEVE}; background:transparent;")
        self.hata.hide()
        kol.addWidget(self.hata)
        kol.addStretch()
        h.addLayout(kol)
        self.sec = Dugme("Dosya seç", "ikincil", "folder-open", 36)
        self.sec.clicked.connect(self._sec)
        h.addWidget(dugme_kilitle(self.sec))
        h.addStretch()
        self.no_metni = ""

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(T.SARI if self._ustte else T.CIZGI_GUCLU), 1.5, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(T.SARI_SOLUK and OlaySoluk.rgba(T.SARI_SOLUK)) if self._ustte else Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), T.R_KART, T.R_KART)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._ustte = True
            self.yazi.setText(f"Bırak, {self.no_metni or 'bu olaya'} eklensin")
            self.update()

    def dragLeaveEvent(self, e):
        self._ustte = False
        self.yazi.setText("Klibi buraya sürükle ya da")
        self.update()

    def dropEvent(self, e):
        self.dragLeaveEvent(e)
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self._ver(u.toLocalFile())
                break

    def _sec(self):
        bas = str(Path.home() / "Downloads") if (Path.home() / "Downloads").is_dir() else str(Path.home())
        try:
            k = D.ayarlari_oku().indirme_klasorleri
            if k:
                bas = k[0]
        except Exception:       # noqa
            pass
        yol, _ = QFileDialog.getOpenFileName(self, "Klip dosyasını seç", bas, "Video (*.mp4)")
        if yol:
            self._ver(yol)

    def _ver(self, yol):
        if not yol.lower().endswith(".mp4"):
            self.hata.setText("Bu dosya video değil (.mp4 olmalı).")
            self.hata.show()
            return
        self.hata.hide()
        self.dosyaSecildi.emit(yol)


class OlaySoluk:
    @staticmethod
    def rgba(s):
        a = [x.strip() for x in s[s.index("(") + 1:s.rindex(")")].split(",")]
        return QColor(int(a[0]), int(a[1]), int(a[2]), int(a[3]))


# --------------------------------------------------------------------------- sayfa
class OlayDetaySayfasi(Sayfa):
    def __init__(self, depo=None, pencere=None):
        super().__init__(depo, pencere)
        self.olay = None
        self.paket = None
        self._yukleniyor = False
        self._yerlesim = None
        self._yokla_calisiyor = False
        self._kesit_calisiyor = False
        self._ilk_sekme = None
        self._elle_acik = False
        self._klip_say = 0
        self.kd = KD.al(depo) if depo is not None else None
        self.setObjectName("OlayDetay")
        self._kur()
        self.t = QTimer(self)
        self.t.setInterval(YOKLA_MS)
        self.t.timeout.connect(self._yokla)
        self.sinif_degisti.connect(lambda s: self._yerlestir())
        if self.kd is not None:
            self.kd.durumlar_degisti.connect(self._kesit_yaz)
            self.kd.motor_degisti.connect(self._kesit_yaz)
        for tus, fn in (("1", lambda: self._sekme_tus("kesit")), ("2", lambda: self._sekme_tus("genis")), ("3", lambda: self._sekme_tus("tepki")),
                        ("4", lambda: self._sekme_tus("taslak")), ("Space", lambda: self._oynat_tus("oynat")), ("Left", lambda: self._oynat_tus("geri")),
                        ("Right", lambda: self._oynat_tus("ileri")), ("Up", lambda: self._oynat_tus("ses+")), ("Down", lambda: self._oynat_tus("ses-")),
                        ("M", lambda: self._oynat_tus("sessiz")), ("F", lambda: self._oynat_tus("tam"))):
            QShortcut(QKeySequence(tus), self, fn, context=Qt.WidgetWithChildrenShortcut)
        for tus, fn in (("[", lambda: self._komsu(-1)), ("]", lambda: self._komsu(1)), ("Ctrl+F", lambda: self.chat.odak_ara())):
            QShortcut(QKeySequence(tus), self, fn, context=Qt.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------ sayfa kancaları
    def baslik(self):
        return "Olaylar"

    def yol(self):
        if self.olay is None:
            return ["Olay"]
        return [f"#{self.olay.no:03d} · {B.gosterim_adi(self.olay.yayinci)}"]

    def ac(self, olay=None, tarih=None, no=None, sekme=None, **kw):
        self._ilk_sekme = sekme
        self._elle_acik = False
        if olay is None and no is not None:
            tarih = tarih or D.sv.bugun()
            olay = next((o for o in D.sv.olaylari_getir(tarih) if o.no == int(no)), None)
        self.olay = olay
        self.paket = None
        self.verticalScrollBar().setValue(0)
        if olay is None or not D.olay_klasoru_var(olay):
            self._bulunamadi()
            return
        self.yigin_goster("yukleniyor")
        self._baslik_yaz()
        self._yukle()

    def gorundu(self):
        self.t.start()
        if self.kd is not None and not getattr(self, "_hizli", False):
            self._hizli = True
            self.kd.hizli_ata(True)
        if self.paket is not None:
            self._kesit_yaz()

    def gizlendi(self):
        self.t.stop()
        if self.kd is not None and getattr(self, "_hizli", False):
            self._hizli = False
            self.kd.hizli_ata(False)
        self.oynatici.kapat()           # dosya bırakılır (yeniden yazılırken kilit/çökme olmasın)
        self.oto.birak()
        self._vd_t.stop()

    # ------------------------------------------------------------ kurulum
    def _kur(self):
        self.kok.setSpacing(16)
        # ---- üst başlık kartı
        self.ust = QFrame()
        self.ust.setObjectName("Kart")
        uv = QVBoxLayout(self.ust)
        uv.setContentsMargins(24, 14, 24, 14)
        uv.setSpacing(10)
        satir1 = QHBoxLayout()
        satir1.setSpacing(20)
        self._satir1 = satir1
        self.p_komsu = QHBoxLayout()
        self.b_once = Dugme("", "ikincil", "chevron-left", 36)
        self.b_once.setToolTip("Önceki olay ([)")
        self.b_once.clicked.connect(lambda: self._komsu(-1))
        self.b_sonra = Dugme("", "ikincil", "chevron-right", 36)
        self.b_sonra.setToolTip("Sonraki olay (])")
        self.b_sonra.clicked.connect(lambda: self._komsu(1))
        self.no_et = QLabel("#000")
        self.no_et.setStyleSheet(f"{T.tip_qss('mono')} font-size:18px; font-weight:700; color:{T.YAZI2};")
        self.avatar = QLabel()
        self.avatar.setFixedSize(40, 40)
        self.yay_ad = QLabel("")
        self.yay_ad.setCursor(Qt.PointingHandCursor)
        self.yay_ad.setStyleSheet(f"{T.tip_qss('baslik1')} color:{T.YAZI};")
        self.yay_ad.mouseReleaseEvent = lambda e: self._yayinciya_git()
        self.zaman_et = QLabel("")
        self.zaman_et.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2};")
        satir1.addWidget(self.b_once)
        satir1.addWidget(self.b_sonra)
        satir1.addWidget(self.no_et)
        satir1.addWidget(self.avatar)
        kn = QVBoxLayout()
        kn.setSpacing(0)
        kn.addWidget(self.yay_ad)
        zr_w = QWidget()
        zr = AkisDuzeni(zr_w, 12, 4)                    # dar alanda kesit çipi alt satıra kayar
        zr.setContentsMargins(0, 0, 0, 0)
        zr.addWidget(self.zaman_et)
        self.kcip = KesitCipi("buyuk", ikinci_satir=False)
        self.kcip.eylem_acik = False
        zr.addWidget(self.kcip)
        kn.addWidget(zr_w)
        self._zaman_satiri = zr
        satir1.addLayout(kn)
        satir1.addStretch(1)
        pk = QVBoxLayout()
        pk.setSpacing(0)
        self.puan = QLabel("")
        self.puan.setStyleSheet(f"{T.tip_qss('sayi_xl')} color:{T.SARI};")
        self.puan.setAlignment(Qt.AlignRight)
        self.puan_alt = QLabel("")
        self.puan_alt.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};")
        self.puan_alt.setAlignment(Qt.AlignRight)
        pk.addWidget(self.puan)
        pk.addWidget(self.puan_alt)
        satir1.addLayout(pk)
        uv.addLayout(satir1)
        ay = QFrame()
        ay.setFixedHeight(1)
        ay.setStyleSheet(f"background:{T.CIZGI};")
        uv.addWidget(ay)
        self.dugmeler_w = QWidget()
        self.dugmeler = AkisDuzeni(self.dugmeler_w, 8, 8)
        uv.addWidget(self.dugmeler_w)
        self.b_kick = Dugme("Kick'te aç", "ikincil", "external-link", 40)
        self.b_kick.clicked.connect(self._kick)
        self.vod_cip = QFrame()
        self.vod_cip.setObjectName("VodCip")
        self.vod_cip.setStyleSheet(f"QFrame#VodCip {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI}; border-radius:{T.R_DUGME}px; }}")
        vh = QHBoxLayout(self.vod_cip)
        vh.setContentsMargins(12, 0, 4, 0)
        vh.setSpacing(8)
        self.vod_et = QLabel("")
        self.vod_et.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI}; background:transparent;")
        vh.addWidget(self.vod_et)
        self.vod_kop = Dugme("", "hayalet", "copy", 36)
        self.vod_kop.clicked.connect(self._vod_kopyala)
        vh.addWidget(self.vod_kop)
        self.vod_cip.setFixedHeight(40)
        self.vod_cip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        vh.setSizeConstraint(QHBoxLayout.SetFixedSize)
        self.b_klasor = Dugme("Klasörü aç", "ikincil", "folder-open", 40)
        self.b_klasor.clicked.connect(self._klasor)
        self.b_kesit = Dugme("Elle kesit ekle", "ikincil", "upload", 40)
        self.b_kesit.clicked.connect(self._kesit_sec)
        self.b_kesit_al = Dugme("Kesiti Al", "birincil", "download", 40)
        self.b_kesit_al.clicked.connect(lambda: self._kesit_al(False))
        self.b_kesit_al.hide()
        self.etiket_cip_yer = QWidget()
        self.etiket_cip_lay = QHBoxLayout(self.etiket_cip_yer)
        self.etiket_cip_lay.setContentsMargins(0, 0, 0, 0)
        self.b_gercek = Dugme("Gerçek", "ikincil", "thumbs-up", 40)
        self.b_gercek.clicked.connect(lambda: self._etiketle("gercek"))
        self.b_sahte = Dugme("Sahte…", "ikincil", "thumbs-down", 40)
        self.b_sahte.clicked.connect(lambda: self._etiketle("sahte"))
        self.b_daha = Dugme("", "ikincil", "ellipsis", 40)
        self.b_daha.setFixedSize(40, 40)
        self.b_daha.setToolTip("Diğer işlemler")
        self.b_daha.clicked.connect(self._daha_menu)
        kn.addSpacing(4)
        kn.addWidget(self.etiket_cip_yer, 0, Qt.AlignmentFlag.AlignLeft)
        for w in (self.b_kick, self.vod_cip, self.b_klasor, self.b_kesit_al, self.b_kesit, self.b_gercek, self.b_sahte, self.b_daha):
            self.dugmeler.addWidget(w)
        self.kok.addWidget(self.ust)
        # ---- bölümler
        self.grafik_b = _Bolum("Olay çevresi hız (±60 sn)")
        from arayuz.ortak.grafik import HizGrafigi
        self.grafik = HizGrafigi("olay")
        self.grafik.setMinimumHeight(130)
        self.grafik.setFixedHeight(150)
        self.grafik_b.govde.addWidget(self.grafik)
        self._eksen_ayarla()
        self.encok_b = _Bolum("En çok yazılanlar")
        self.encok_yer = QVBoxLayout()
        self.encok_yer.setSpacing(2)
        self.encok_b.govde.addLayout(self.encok_yer)
        self.yorum_b = YorumBolumu()
        self.yorum_b.yenileIstegi.connect(lambda: self._yorum_yenile())
        self.yorum_b.tekYenileIstegi.connect(lambda i: self._yorum_yenile([i]))
        self.dosya_b = _Bolum("Dosyalar")
        self.dosya = DosyaDurumu()
        self.dosya.ac.connect(self._dosya_ac)
        self.dosya.tekrar.connect(self._tekrar_uret)
        self.dosya_b.govde.addWidget(self.dosya)
        self.birak = KesitBirakAlani()
        self.birak.dosyaSecildi.connect(self._kesit_ekle)
        self.dosya_b.govde.addWidget(self.birak)
        self.dosya_b.govde.addStretch(1)
        self.chat = ChatBolumu()
        # v3: dosya şeridi (ham/edit ayrımı), Neden olay?, Oto edit, YouTube'a hazırla
        self.serit = DosyaSeridi()
        self.neden = NedenOlayKarti()
        self.neden.atla.connect(self._neden_atla)
        self.neden.puanla.connect(self._puanla)
        self.oto = OtoEditBolumu()
        self.oto.edit_degisti.connect(self._v3_yaz)
        self.oto.oto_edit_istegi.connect(self._oto_edit_ac)
        self.yt_hazir = YouTubeHazirla()
        self.yt_hazir.istek.connect(self._youtube_hazirla)
        self._vd_t = QTimer(self)
        self._vd_t.setInterval(2000)
        self._vd_t.timeout.connect(self._vd_yokla)
        self.oyn_baslik = etiket("", "mikro", T.SARI)
        self.oynatici = Oynatici()
        self.oynatici.sekme_degisti.connect(lambda a: self._oyn_baslik_yaz())
        if self.oynatici.oynat is not None:
            self.oynatici.oynat.positionChanged.connect(self._konum_esle)
            self.oynatici.oynat.durationChanged.connect(self._sure_esle)
        self.oynatici.istek.connect(self._kesit_istek)
        self.oynatici.sekme_degisti.connect(lambda a: None)
        self.oynatici.an_istek.connect(self._an_isaretle)
        self.oynatici.an_geri_istek.connect(self._an_geri_al)
        self.oynatici.tam_degisti.connect(lambda a: None if a else self._yer_ertele())     # tam ekranda yerleşim dokunulmaz
        self._an_yuklenen = ""
        self.kesit_karti = KesitDurumKarti()
        self.kesit_karti.istek.connect(self._kesit_istek)
        self.klip_b = KlipListesi()
        self.klip_b.oynat.connect(self._klip_oynat)
        self.klip_b.istek.connect(self._klip_istek)
        self.klip_b.ayarlar_ac.connect(lambda: self.pencere.gezin("ayarlar", bolum="kesit") if self.pencere else None)
        self.klip_b.tekrar_oku.connect(self._klipleri_oku)
        self.govde_w = QWidget()
        self.govde_l = QVBoxLayout(self.govde_w)
        self.govde_l.setContentsMargins(0, 0, 0, 0)
        self.govde_l.setSpacing(16)
        self.govde_l.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._satirlar = []
        self.govde_l.addWidget(self.serit)           # kalıcı üst şerit: Ham: kesit.mp4 · Edit: oto_edit.mp4
        self.kok.addWidget(self.govde_w)
        # yükleniyor / hata / yok durumu
        self.durum_w = QWidget()
        self.durum_l = QVBoxLayout(self.durum_w)
        self.durum_l.setContentsMargins(0, 0, 0, 0)
        self.kok.addWidget(self.durum_w)
        self.kok.addStretch(1)
        self.govde_w.hide()
        self.durum_w.hide()
        self._yerlestir()

    def _icerikler(self):
        return (self.oyn_baslik, self.oynatici, self.neden, self.oto, self.yt_hazir, self.grafik_b, self.encok_b, self.yorum_b, self.kesit_karti, self.dosya_b, self.klip_b, self.chat)

    @staticmethod
    def _kolon(widgetlar):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(16)
        for x in widgetlar:
            l.addWidget(x)
        l.addStretch(1)
        return w

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._yer_ertele()

    def _yer_ertele(self):
        """Dar kipe geçiş birleştirilir (tek zamanlayıcı); tam ekran çıkışındaki geçici boyutlara kapılmaz."""
        if not hasattr(self, "_yer_t"):
            self._yer_t = QTimer(self); self._yer_t.setSingleShot(True); self._yer_t.setInterval(150); self._yer_t.timeout.connect(self._yerlestir)
        self._yer_t.start()

    def _yerlestir(self):
        if not shiboken6.isValid(self):
            return
        s = self.sinif
        if s == "S" and self.icerik_genislik() < 780:
            s = "D"                                     # dar kip: tek sütun
        if s == "D" and not self.oynatici.tam_aktif:
            self.oynatici.sinif_ata("S", self.icerik_genislik() - 34)       # video kutusu genişliğe uyar
        if s == self._yerlesim or self.oynatici.tam_aktif:
            return
        self._yerlesim = s
        self.avatar.setVisible(s != "D"); self._satir1.setSpacing(12 if s == "D" else 20)       # dar kipte başlık satırı sıkışmasın
        if s != "D":
            self.oynatici.sinif_ata(s)
        for w in self._icerikler():
            w.setParent(None)
        for r in self._satirlar:
            self.govde_l.removeWidget(r)
            r.deleteLater()
        self._satirlar = []

        def satir(parcalar):
            r = QWidget()
            h = QHBoxLayout(r)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(16)
            h.setAlignment(Qt.AlignmentFlag.AlignTop)
            for w, st in parcalar:
                h.addWidget(w, st)
            self.govde_l.addWidget(r)
            self._satirlar.append(r)
        if s == "L":
            satir([(self._kolon([self.oyn_baslik, self.oynatici, self.oto]), 700), (self._kolon([self.neden, self.yt_hazir, self.kesit_karti, self.dosya_b]), 440), (self._kolon([self.klip_b]), 452)])
            satir([(self._kolon([self.grafik_b, self.encok_b]), 520), (self.chat, 600), (self._kolon([self.yorum_b]), 472)])
            self.chat.setMinimumHeight(620)
            self.grafik.setFixedHeight(200)
        elif s == "D":
            satir([(self._kolon([self.oyn_baslik, self.oynatici, self.neden, self.oto, self.yt_hazir, self.kesit_karti, self.grafik_b, self.encok_b, self.chat, self.yorum_b, self.dosya_b, self.klip_b]), 1)])
            self.chat.setMinimumHeight(520)
            self.grafik.setFixedHeight(150)
        else:
            # 1280'de chat ilk ekranda: oynatıcı + kesit kartı solda, chat sağda; geri kalan bölümler altta
            satir([(self._kolon([self.oyn_baslik, self.oynatici, self.neden, self.oto, self.yt_hazir, self.kesit_karti]), 58), (self.chat, 42)])
            satir([(self._kolon([self.grafik_b, self.encok_b, self.yorum_b]), 58), (self._kolon([self.dosya_b, self.klip_b]), 42)])
            self.chat.setMinimumHeight(560)
            self.grafik.setFixedHeight(150)
        for w in self._icerikler():
            w.show()

    def _eksen_ayarla(self):
        """Sol eksene 'msj/dk' birimi; alt eksende 15 sn'de bir HH:MM:SS etiketi."""
        import types
        from datetime import datetime
        try:
            sol, alt = self.grafik.getAxis("left"), self.grafik.getAxis("bottom")
            sol.setLabel("msj/dk")

            def degerler(self_, mn, mx, size):
                adim = 15 if (mx - mn) <= 150 else 30
                ilk = int(mn // adim + 1) * adim
                n = max(1, int(size // 70))
                tum = list(range(ilk, int(mx) + 1, adim))
                k = max(1, len(tum) // n + (1 if len(tum) % n else 0))
                return [(adim * k, tum[::k])]

            def metinler(self_, values, scale, spacing):
                return [datetime.fromtimestamp(v).strftime("%H:%M:%S") for v in values]
            alt.tickValues = types.MethodType(degerler, alt)
            alt.tickStrings = types.MethodType(metinler, alt)
        except Exception:       # noqa
            pass

    def yigin_goster(self, ne, **kw):
        for i in reversed(range(self.durum_l.count())):
            it = self.durum_l.takeAt(i)
            w = it.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if ne == "ana":
            self.govde_w.show()
            self.durum_w.hide()
            return
        self.durum_w.show()
        if ne == "yukleniyor":
            self.govde_w.hide()
            kutu = QWidget()
            l = QGridLayout(kutu)
            l.setSpacing(16)
            for i, (en, boy) in enumerate(((0, 280), (0, 220), (0, 360))):
                s = Iskelet(None, boy)
                s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                l.addWidget(s, 0 if i < 2 else 1, i % 2 if i < 2 else 0, 1, 1 if i < 2 else 2)
            self.durum_l.addWidget(kutu)
        elif ne == "hata":
            self.govde_w.hide()
            self.durum_l.addWidget(HataPaneli("Olay bilgileri okunamadı.", kw.get("metin", ""),
                                              [("Tekrar dene", self._yukle)]))
        elif ne == "yok":
            self.govde_w.hide()
            self.durum_l.addWidget(BosDurum("alert-circle", "Bu olayın klasörü bulunamadı.", "Klasör taşınmış ya da silinmiş olabilir.",
                                            ("Olaylar'a dön", lambda: self.pencere.gezin("olaylar") if self.pencere else None)))

    def _bulunamadi(self):
        self.yigin_goster("yok")
        for w in (self.ust,):
            w.hide()

    # ------------------------------------------------------------ veri
    def _yukle(self):
        if self.olay is None:
            return
        self.ust.show()
        self.yigin_goster("yukleniyor")
        self.chat.yukleniyor()
        olay = self.olay
        def is_():
            return D.olay_paketi(olay), KD.kesit_durumu(olay)

        def ok(r, o=olay):
            if self.kd is not None and o is self.olay:
                self.kd.izle([o])
                self.kd.durumlar[o.olay_id] = r[1]
            self._geldi(o, r[0])
        D.arka(is_, ok=ok, hata=lambda e: self.yigin_goster("hata", metin=D.hata_metni(e)))

    def _geldi(self, olay, p):
        if olay is not self.olay:
            return
        self.paket = p
        self.yigin_goster("ana")
        self._yerlestir()
        self._baslik_yaz()
        self._grafik_yaz()
        self._encok_yaz()
        self._yorum_yaz()
        self._chat_yaz()
        self._dosya_yaz(p.dosya)
        self.oynatici.ilk_sekme(self._ilk_sekme)
        self._kesit_yaz()
        self._klipleri_oku()
        self._v3_yaz()
        self._neden_yukle()

    def _chat_yaz(self):
        p, o = self.paket, self.olay
        if p.chat is None:
            self.chat.hata(p.chat_hata or "Chat okunamadı.")
            return
        self.chat.doldur(p.chat.mesajlar, o.an, o.saat, p.isaretli, o.yayinci)

    def _baslik_yaz(self):
        o = self.olay
        self.no_et.setText(f"#{o.no:03d}")
        self.avatar.setPixmap(avatar_pixmap(o.yayinci, 40))
        self.yay_ad.setText(B.gosterim_adi(o.yayinci) + ("  · Klip yoğunluğu" if o.tur == "klip" else ""))
        self.zaman_et.setText(f"{o.tarih} · {o.saat}")
        self.puan.setText(B.kat(o.puan))
        self.puan_alt.setText(f"normalin {B.sayi(o.puan, 1)} katı")
        vod = o.vod_zamani
        self.vod_et.setText(f"VOD'da {vod}" if vod else "VOD zamanı bilinmiyor")
        self.vod_cip.setToolTip("Kick'te Videolar'dan yayını aç, bu zamana git." if vod else "Yayın başlangıcı kaydedilmedi.")
        self.vod_kop.setVisible(bool(vod))
        self._etiket_yaz()
        self.birak.no_metni = f"#{o.no:03d}'e"
        self._kesit_butonlari()
        self.b_once.setEnabled(False)
        self.b_sonra.setEnabled(False)
        if self.paket:
            ks = self.paket.kardesler
            ids = [x.no for x in ks]
            if o.no in ids:
                i = ids.index(o.no)
                self.b_once.setEnabled(i > 0)
                self.b_sonra.setEnabled(i < len(ids) - 1)
        self.pencere and hasattr(self.pencere, "_ust_yaz") and self.pencere._ust_yaz()

    def _etiket_yaz(self):
        o = self.olay
        temizle(self.etiket_cip_lay)
        if o.etiket == "gercek":
            c = Cip("Gerçek", "canli", "check", tiklanabilir=True)
        elif o.etiket == "sahte":
            c = Cip(("Sahte: " + o.sebep) if o.sebep else "Sahte", "hata", "x", tiklanabilir=True)
            c.setToolTip(("Sahte: " + o.sebep) if o.sebep else "Sahte olarak etiketlendi")
        else:
            c = Cip("Etiketsiz", "gri", "tag")
        if o.etiket:
            c.tiklandi.connect(self._daha_menu)
        self.etiket_cip_lay.addWidget(c)
        self.b_gercek.setVisible(o.etiket != "gercek")
        self.b_sahte.setVisible(o.etiket != "sahte")

    def _grafik_yaz(self):
        p, o = self.paket, self.olay
        if p.chat is None:
            self.grafik.veri_ata([], [], 0, "Hız grafiği çizilemedi.")
            return
        h = p.chat.hiz
        import numpy as np
        sayilar = np.asarray(h.sayilar, dtype=float)
        n = len(sayilar)
        pencere = 5
        k = np.convolve(sayilar, np.ones(pencere), mode="same") * (60.0 / pencere)      # msj/dk (5 sn kayan)
        x = h.baslangic + np.arange(n) * h.kova_sn
        self.grafik.veri_ata(x, k, p.normal_dk, "Bu aralıkta mesaj yok")
        self.grafik.olay_penceresi_ata(o.an, 25, 10)
        enc = (o.en_cok_yazilanlar[0].metin if o.en_cok_yazilanlar else "")
        self.grafik.olaylari_ata([{"no": o.no, "tarih": o.tarih, "zaman": o.an, "puan": o.puan, "etiket": o.etiket,
                                   "metin": (metin_temiz(enc) if enc else ""), "saat": o.saat}])

    def _encok_yaz(self):
        temizle(self.encok_yer)
        a = self.paket.ayrinti
        liste = list(a.en_cok_yazilanlar) if a else []
        if not liste:
            for e in self.olay.en_cok_yazilanlar:
                liste.append(type("E", (), {"metin": e.metin, "adet": e.adet, "farkli_kisi": 0, "ornekler": []})())
        if not liste:
            self.encok_yer.addWidget(BosDurum("message-square", "Tekrarlanan mesaj yok.", "Bu pencerede aynı mesajı yazan olmamış."))
            return
        mx = max(e.adet for e in liste)
        for i, e in enumerate(liste[:10], 1):
            s = _EnCokSatiri(i, e, mx)
            s.secildi.connect(self._grup_sec)
            self.encok_yer.addWidget(s)

    def _grup_sec(self, e):
        self.chat.grup_vurgula(e.metin if e is not None else None)

    def _yorum_yaz(self):
        try:
            maske = D.ayarlari_oku().gorsel_nick != "gercek"
        except Exception:       # noqa
            maske = True
        self.yorum_b.ata(self.paket.yorumlar, maske)

    def _dosya_yaz(self, ds, ilerleme=None):
        if ds is None:
            return
        medya = (ilerleme or {}).get("medya") or ds.uretim_medya or {}
        ip = None
        if medya.get("durum") in ("uretiliyor", "calisiyor") or ds.uretiliyor:
            ip = (str(medya.get("adim") or "hazırlanıyor").replace("_", " "), int(medya.get("yuzde") or 0))
        self.dosya.guncelle(ds, ip, self.kd.durum(self.olay) if self.kd else None, self.kd.motor if self.kd else None)
        self._kesit_butonlari()

    # ------------------------------------------------------------ canlı güncelleme (2 sn)
    def _yokla(self):
        if self.olay is None or self.paket is None or self._yokla_calisiyor or not self.isVisible() or self.window().isMinimized():
            return
        self._yokla_calisiyor = True
        olay = self.olay
        self._yokla_say = getattr(self, "_yokla_say", 0) + 1
        liste_de = self._yokla_say % 3 == 1          # olay listesi (etiket/puan değişimi) 6 sn'de bir; dosya durumu her turda

        def is_():
            return D.dosya_durumu(olay), D.olay_ilerleme(olay), D.yorum_yollari(olay), (D.sv.olaylari_getir(olay.tarih) if liste_de else [])

        def ok(r):
            self._yokla_calisiyor = False
            if olay is not self.olay:
                return
            ds, ip, yorum, olaylar = r
            self._dosya_yaz(ds, ip)
            self._v3_yaz()
            self.oynatici.dosya_kontrol()
            self._klip_say += 1
            if self._klip_say % 3 == 0:
                self._klipleri_oku()
            yeni = next((x for x in olaylar if x.no == olay.no), None)
            if yeni is not None and (yeni.etiket, yeni.sebep, yeni.kesit_var, yeni.puan) != (olay.etiket, olay.sebep, olay.kesit_var, olay.puan):
                self.olay = yeni
                self._baslik_yaz()
            if yorum != self.paket.yorumlar:
                self.paket.yorumlar = yorum
                self._yorum_yaz()
        D.arka(is_, ok=ok, hata=lambda e: setattr(self, "_yokla_calisiyor", False))

    # ------------------------------------------------------------ v3: dosya şeridi, Neden olay?, Oto edit, YouTube
    def _klasor_yolu(self):
        return Path(self.olay.klasor_yolu) if self.olay is not None else None

    def _v3_yaz(self):
        k = self._klasor_yolu()
        if k is None:
            return
        ham, edit = (k / "kesit.mp4").is_file(), (k / "oto_edit.mp4").is_file()
        self.serit.ata(ham, edit)
        self._oyn_baslik_yaz()
        self.oto.ata(k, ham)
        self.yt_hazir.ata(ham or edit)

    def _oyn_baslik_yaz(self):
        ad = {"kesit": ("HAM KESİT", "kesit.mp4"), "genis": ("HAM GENİŞ KESİT", "kesit_genis.mp4"), "tepki": ("TEPKİ ANI", "tepki.mp4"),
              "taslak": ("TASLAK", "taslak.mp4")}.get(self.oynatici.sekme)
        self.oyn_baslik.setText(f"{ad[0]} · {ad[1]}" if ad else "")
        self.oyn_baslik.setVisible(bool(ad))

    def _neden_yukle(self):
        o = self.olay
        if o is None:
            return

        def ok(n):
            if o is not self.olay:
                return
            self._neden_veri = n
            if D.sv.video_degeri_durumu().get("durum") == "calisiyor" and not n:
                self.neden.hesaplaniyor()
                self._vd_t.start()
                return
            self.neden.ata(n, self._kesit_suresi())
        D.arka(lambda: D.sv.olay_nedeni(o.tarih, o.no), ok=ok, hata=lambda e: self.neden.bos_goster())

    def _kesit_suresi(self):
        try:
            if self.oynatici.oynat is not None and self.oynatici.sekme == "kesit" and self.oynatici.oynat.duration() > 0:
                return self.oynatici.oynat.duration() / 1000
        except RuntimeError:
            pass
        return 0.0

    def _konum_esle(self, ms):
        if self.oynatici.sekme == "kesit":
            self.neden.konum_ata(ms / 1000)

    def _sure_esle(self, ms):
        if self.oynatici.sekme == "kesit" and ms > 0:
            self.neden.sure_ata(ms / 1000)

    def _neden_atla(self, sn):
        """Oynatıcıyı kesitteki o saniyeye götürür ve oynatır."""
        if self.oynatici.sekme != "kesit":
            self.oynatici.sekme_sec("kesit")

        def git():
            self.oynatici.sar(sn * 1000)
            if self.oynatici.oynat is not None:
                self.oynatici.oynat.play()
        QTimer.singleShot(250, git)

    def _puanla(self, yeniden=False):
        o = self.olay
        if o is None:
            return
        self.neden.hesaplaniyor()

        def hata(e):
            self._toast("hata", "Puanlama başlatılamadı", D.hata_metni(e))
            self.neden.bos_goster()
        D.arka(lambda: D.sv.video_degeri_hesapla(o.tarih, yeniden), ok=lambda _: self._vd_t.start(), hata=hata)

    def _vd_yokla(self):
        if self.olay is None:
            self._vd_t.stop()
            return

        def ok(d):
            if (d or {}).get("durum") == "calisiyor":
                return
            self._vd_t.stop()
            self._neden_yukle()
        D.arka(D.sv.video_degeri_durumu, ok=ok, hata=lambda e: None)

    def _oto_edit_ac(self):
        if self.olay is not None and self.pencere is not None:
            self.pencere.gezin("oto_edit", olay=self.olay)

    def _youtube_hazirla(self):
        o, k = self.olay, self._klasor_yolu()
        if o is None or k is None or self.pencere is None:
            return
        ham, edit = (k / "kesit.mp4").is_file(), (k / "oto_edit.mp4").is_file()
        dosya = "kesit"
        if ham and edit:
            dosya = "oto_edit" if Onay.sor(self, "Hangi dosya hazırlansın?", "Oto edit sürümü dikey ve altyazılıdır. Ham kesit hiç değişmemiş orijinal videodur.",
                                           "Ham kesiti", "Oto edit sürümünü") else "kesit"
        elif edit:
            dosya = "oto_edit"
        self.pencere.gezin("youtube", olay=(o.tarih, o.no), dosya=dosya)

    # ------------------------------------------------------------ eylemler
    def _toast(self, tur, baslik, metin="", eylemler=None):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin, eylemler)

    def _yayinciya_git(self):
        if self.olay and self.pencere:
            self.pencere.gezin("yayinci", ad=self.olay.yayinci, an_no=self.olay.no)

    def _komsu(self, d):
        if self.olay is None or self.paket is None:
            return
        ks = self.paket.kardesler
        ids = [x.no for x in ks]
        if self.olay.no in ids:
            i = ids.index(self.olay.no) + d
            if 0 <= i < len(ks):
                if self.pencere:
                    self.pencere.gezin("olay_detay", olay=ks[i])
                else:
                    self.ac(olay=ks[i])

    def _kick(self):
        o = self.olay
        try:
            b = self.paket.kick if self.paket and self.paket.kick else D.kick_baglanti(o)
        except Exception as e:      # noqa
            return self._toast("hata", "Kick açılamadı", D.hata_metni(e))
        QDesktopServices.openUrl(QUrl(b.url))

    def _vod_kopyala(self):
        if self.olay and self.olay.vod_zamani:
            panoya(self.olay.vod_zamani)
            self.vod_kop.setIcon(ikon("check", 16, T.CANLI))
            QTimer.singleShot(2000, lambda: self.vod_kop.setIcon(ikon("copy", 16, T.YAZI)))

    def _klasor(self):
        o = self.olay
        D.arka(D.klasoru_ac, o, hata=lambda e: self._toast("hata", "Klasör açılamadı", f"Klasör bulunamadı: {o.klasor_yolu}"))

    def _dosya_ac(self, yol):
        if not D.dosya_ac(yol):
            self._toast("hata", "Dosya açılamadı", "Bu dosyayı açacak bir uygulama bulunamadı.")

    def _etiketle(self, ne):
        o = self.olay
        sebep = ""
        if ne == "sahte":
            sebep = SebepDiyalogu.sor(self, f"#{o.no:03d}", D.onceki_sebepler())
            if sebep is None:
                return

        def ok(yeni):
            self.olay = yeni
            self._baslik_yaz()
            self._toast("basari", f"#{o.no:03d} {'Gerçek' if ne == 'gercek' else 'Sahte'} olarak işaretlendi", "",
                        [("Geri al", self._etiket_kaldir)])
        D.arka(D.etiketle, o, ne, sebep, ok=ok, hata=lambda e: self._toast("hata", "İşaretlenemedi", D.hata_metni(e)))

    def _etiket_kaldir(self):
        def ok(yeni):
            self.olay = yeni
            self._baslik_yaz()
        D.arka(D.etiketi_kaldir, self.olay, ok=ok, hata=lambda e: self._toast("hata", "Etiket kaldırılamadı", D.hata_metni(e)))

    def _daha_menu(self):
        m = QMenu(self)
        o = self.olay
        if o.etiket != "gercek":
            m.addAction("Gerçek yap").triggered.connect(lambda: self._etiketle("gercek"))
        if o.etiket != "sahte":
            m.addAction("Sahte yap…").triggered.connect(lambda: self._etiketle("sahte"))
        if o.etiket:
            m.addAction("Etiketi kaldır").triggered.connect(self._etiket_kaldir)
        m.addSeparator()
        m.addAction("Olayı yeniden üret").triggered.connect(lambda: self._tekrar_uret(None))
        if (Path(o.klasor_yolu) / "yorumlar_onceki").is_dir():
            m.addAction("Önceki yorumları geri getir").triggered.connect(self._yorum_geri)
        m.exec(self.b_daha.mapToGlobal(QPoint(0, self.b_daha.height() + 4)))

    def _tekrar_uret(self, ad):
        o = self.olay
        medya = ad in ("tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4")
        fn = (lambda: D.kesit_tekrar(o)) if medya else (lambda: D.olayi_yeniden_uret(o))
        D.arka(fn, ok=lambda _: self._toast("bilgi", "Yeniden hazırlanıyor…", "Birkaç saniye içinde dosyalar güncellenir."),
               hata=lambda e: self._toast("hata", "Başlatılamadı", D.hata_metni(e)))

    def _yorum_yenile(self, sadece=None):
        o = self.olay
        self.yorum_b.yenile_d.yukleniyor(True)

        def ok(yollar):
            self.yorum_b.yenile_d.yukleniyor(False)
            self.paket.yorumlar = list(yollar)
            self._yorum_yaz()
            self._toast("basari", "Yorumlar yeniden seçildi", "", [("Geri al", self._yorum_geri)])

        def hata(e):
            self.yorum_b.yenile_d.yukleniyor(False)
            self._toast("hata", "Yorumlar yenilenemedi", D.hata_metni(e))
        D.arka(D.yorumlari_yenile, o, sadece, ok=ok, hata=hata)

    def _yorum_geri(self):
        o = self.olay

        def ok(yollar):
            self.paket.yorumlar = list(yollar)
            self._yorum_yaz()
        D.arka(D.yorumlari_geri_al, o, ok=ok, hata=lambda e: self._toast("hata", "Geri alınamadı", D.hata_metni(e)))

    def _kesit_sec(self):
        if self.olay.kesit_var:
            if not Onay.sor(self, "Kesit değiştirilsin mi?", "Mevcut kesit yedeklenip yenisi kullanılsın mı?", "Vazgeç", "Evet, değiştir"):
                return
        self.birak._sec()

    def _kesit_ekle(self, yol):
        if self._kesit_calisiyor:
            return
        o = self.olay
        degistir = bool(o.kesit_var)
        if degistir and not Onay.sor(self, "Kesit değiştirilsin mi?", "Mevcut kesit yedeklenip yenisi kullanılsın mı?",
                                     "Vazgeç", "Evet, değiştir"):
            return
        self._kesit_calisiyor = True
        self.b_kesit.yukleniyor(True)

        def ok(_):
            self._kesit_calisiyor = False
            self.b_kesit.yukleniyor(False)
            self._toast("basari", f"Kesit #{o.no:03d}'e eklendi. Hazırlanıyor…")
            yeni = next((x for x in D.sv.olaylari_getir(o.tarih) if x.no == o.no), None)
            if yeni:
                self.olay = yeni
                self._baslik_yaz()
            self._yokla()

        def hata(e):
            self._kesit_calisiyor = False
            self.b_kesit.yukleniyor(False)
            self._toast("hata", "Kesit eklenemedi", D.hata_metni(e))
        D.arka(D.kesit_ekle, o, yol, degistir, ok=ok, hata=hata)


    # ------------------------------------------------------------ otomatik kesit (§16)
    def _kesit_butonlari(self):
        o = self.olay
        if o is None or self.kd is None:
            return
        d = self.kd.durum(o)
        varsa = bool(o.kesit_var) or d.durum == "hazir"
        yok = d.durum in ("basarisiz", "kapali", "yok") and not varsa
        self.b_kesit.setText("Kesiti değiştir" if varsa else "Elle kesit ekle")
        self.b_kesit.setMinimumWidth(self.b_kesit.sizeHint().width() + 4)
        self.b_kesit_al.setVisible(yok)
        self.b_kesit_al.setMinimumWidth(self.b_kesit_al.sizeHint().width() + 4)
        self.birak.setVisible((yok and not varsa) or self._elle_acik)

    def _kesit_yaz(self):
        if self.olay is None or self.kd is None or self.paket is None:
            return
        o, m = self.olay, self.kd.motor
        d = self.kd.durum(o)
        self.kcip.ata(d, m, o.yayinci)
        self.kesit_karti.ata(d, m, self.kd.kuyruk, o.yayinci)
        self.oynatici.ata(o, d, m)
        self._an_yukle(o)
        self._kesit_butonlari()

    # ---- "Asıl an burada" (servis: an_isaretle / an_isareti_sil / an_isaretleri)
    def _an_yukle(self, o):
        if o.olay_id == self._an_yuklenen:
            return
        self._an_yuklenen = o.olay_id
        D.arka(KD.an_isareti, o, ok=lambda r, o=o: self._an_geldi(o, r), hata=lambda e: None)

    def _an_geldi(self, o, r):
        if self.olay is None or self.olay.olay_id != o.olay_id:
            return
        if r:
            self.oynatici.an_ata(r.get("dosya") or "kesit", r.get("video_sn"))
        else:
            self.oynatici.an_temizle()

    def _an_isaretle(self, dosya, sn):
        o = self.olay
        if o is None:
            return
        if not KD.isaret_destegi():
            self._toast("hata", "İşaretlenemedi", "Bu özellik henüz hazır değil. Uygulamayı güncelleyip tekrar dene.")
            return

        def ok(_):
            if self.olay is not None and self.olay.olay_id == o.olay_id:
                self.oynatici.an_ata(dosya, sn, yeni=True)
        D.arka(KD.an_isaretle, o, dosya, sn, ok=ok,
               hata=lambda e: self._toast("hata", "İşaretlenemedi", D.hata_metni(e)))

    def _an_geri_al(self):
        o = self.olay
        if o is None:
            return

        def ok(_):
            if self.olay is not None and self.olay.olay_id == o.olay_id:
                self.oynatici.an_temizle()
                self._toast("bilgi", "İşaret geri alındı.")
        D.arka(KD.an_isareti_sil, o, ok=ok, hata=lambda e: self._toast("hata", "İşaret geri alınamadı", D.hata_metni(e)))

    def _klipleri_oku(self):
        o = self.olay
        if o is None:
            return
        try:
            kapali = KD.kesit_ayarlari().get("izleyici_klipleri", True) is False
        except Exception:       # noqa
            kapali = False
        if kapali:
            self.klip_b.kapali()
            return
        D.arka(KD.izleyici_klipleri, o, ok=lambda l, o=o: self.klip_b.ata(l) if o is self.olay else None,
               hata=lambda e: self.klip_b.hata())

    def _klip_oynat(self, k):
        self.verticalScrollBar().setValue(0)
        self.oynatici.klip_oynat(k.yol, f"{k.dosya} · paylaşan {k.paylasan or 'izleyici'}")

    def _klip_istek(self, ne, k):
        o = self.olay
        if ne == "klasor":
            D.dosya_ac(str(Path(o.klasor_yolu) / "klipler"))
        elif ne == "kick" and k.kick_url:
            QDesktopServices.openUrl(QUrl(k.kick_url))
        elif ne == "tekrar":
            D.arka(KD.izleyici_klibi_tekrar, o, k.dosya, ok=lambda _: self._klipleri_oku(),
                   hata=lambda e: self._toast("hata", "Klip tekrar denenemedi", D.hata_metni(e)))

    def _tus_uygun(self, buton_olmasin=False):
        f = QApplication.focusWidget()
        if isinstance(f, (QLineEdit, QPlainTextEdit, QSpinBox)):
            return False
        if buton_olmasin and isinstance(f, QAbstractButton):
            return False
        return self.isVisible() and self.olay is not None

    def _sekme_tus(self, ad):
        if self._tus_uygun() and self.oynatici.sekmeler._d[ad].isEnabled():
            self.oynatici.sekme_sec(ad)

    def _oynat_tus(self, ne):
        if not self._tus_uygun(buton_olmasin=ne == "oynat"):
            return
        o = self.oynatici
        {"oynat": o.oynat_duraklat, "geri": lambda: o.ileri_geri(-5), "ileri": lambda: o.ileri_geri(5), "ses+": lambda: o.ses_degistir(5),
         "ses-": lambda: o.ses_degistir(-5), "sessiz": o.sessiz_degistir, "tam": o.tam_ekran}[ne]()

    def _kesit_istek(self, ne):
        if ne in ("tekrar", "al"):
            self._kesit_al(False)
        elif ne == "yeniden_al":
            d = self.kd.durum(self.olay)
            if d.durum == "hazir" and not Onay.sor(self, "Kesit yeniden alınsın mı?", "Mevcut kesit ve geniş kesit yedeklenip yenileri indirilsin mi?",
                                                  "Vazgeç", "Yeniden Al"):
                return
            self._kesit_al(d.durum == "hazir")
        elif ne == "elle":
            self._elle_acik = True
            self._kesit_butonlari()
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum() // 3)
        elif ne == "devam":
            D.arka(KD.motor_devam, ok=lambda _: self.kd.yenile(), hata=lambda e: self._toast("hata", "Devam edilemedi", D.hata_metni(e)))
        elif ne == "pencere":
            self._pencere_diyalogu()
        elif ne == "ayrinti":
            self._ayrinti()

    def _kesit_al(self, yeniden, **pencere):
        o = self.olay
        if yeniden:
            self.oynatici.birak()           # dosya kilidi olmasın
        self.kesit_karti.yukleniyor(True)

        def ok(r):
            self.kesit_karti.yukleniyor(False)
            ned = r.get("reddedildi_nedeni", "")
            if ned == "engel":
                self._toast("uyari", f"#{o.no:03d} sıraya alındı", "Kick engelledi; süre dolunca denenecek.")
            elif ned == "duraklatildi":
                self._toast("uyari", f"#{o.no:03d} sıraya alındı", "Otomatik kesit duraklatıldı. Önce Devam et.", [("Devam et", lambda: self._kesit_istek("devam"))])
            elif ned == "saatlik_sinir":
                self._toast("uyari", f"#{o.no:03d} sıraya alındı", "Saatlik indirme sınırı doldu; sırası gelince başlar.")
            else:
                self._toast("bilgi", f"#{o.no:03d} kuyruğa eklendi.")
            self.kd.yenile()

        def hata(e):
            self.kesit_karti.yukleniyor(False)
            self._toast("hata", "Kesit istenemedi", D.hata_metni(e))
        D.arka(lambda: KD.kesit_al(o, yeniden=yeniden, **pencere), ok=ok, hata=hata)

    def _pencere_diyalogu(self):
        o = self.olay
        try:
            ayar = KD.kesit_ayarlari()
        except Exception:       # noqa
            ayar = {}
        dlg = PencereDiyalogu(self, o, self.kd.durum(o), ayar)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        r = dlg.sonuc()
        var = self.kd.durum(o).durum == "hazir"
        pen = {"kesit": r["kesit"], "genis": r["genis"]}
        if r["kesit"]:
            pen.update({k: r[k] for k in ("on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn")})
        if r["genis"]:
            pen.update(genis_on_sn=r["genis_on_sn"], genis_son_sn=r["genis_son_sn"])
        self._kesit_al(var, **pen)
        if r["kaydet"]:
            yeni = {k: v for k, v in ayar.items() if k not in KD.ESKI_PENCERE_ANAHTARLARI}
            yeni.update({k: r[k] for k in ("on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn", "genis_on_sn", "genis_son_sn")})

            def ok(_):
                self._toast("bilgi", "Pencereler ayarlara kaydedildi", "Yeni pencereler sonraki olaylardan itibaren geçerli.")
            D.arka(KD.kesit_ayarlari_kaydet, yeni, ok=ok, hata=lambda e: self._toast("hata", "Ayarlar kaydedilemedi", D.hata_metni(e)))

    def _ayrinti(self):
        from arayuz.ortak.bilesenler2 import DiyalogTaban

        def goster(metin):
            dlg = DiyalogTaban(self, 560, "Kesit ayrıntısı")
            kutu = QPlainTextEdit(metin)
            kutu.setReadOnly(True)
            kutu.setFixedHeight(260)
            kutu.setStyleSheet(f"{T.tip_qss('mono')} font-size:12px; background:{T.ZEMIN}; color:{T.YAZI2}; border:1px solid {T.CIZGI};")
            dlg.govde.addWidget(kutu)
            dlg.butonlar("Kapat", "Tamam")
            dlg.exec()
        D.arka(KD.detay_logu, ok=goster, hata=lambda e: goster(D.hata_metni(e)))
