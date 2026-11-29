"""Yayıncı ayrıntısından bağımsız, pencere içinde kalan sürüklenebilir mini canlı oynatıcı."""
from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizeGrip, QVBoxLayout, QWidget

from . import tema as T
from . import bicim as B
from .bilesenler import Dugme
from .canli_video import CanliVideo


class MiniOynatici(QFrame):
    """CanliVideo'yu tek bir sabit ebeveynde tutar; ayrıntı yuvasıyla mini görünüm arasında taşır."""
    def __init__(self, pencere, depo, kopru):
        super().__init__(pencere)
        self.pencere = pencere
        self.sayfa = None
        self.yuva = None
        self.mini = False
        self._surukleme = None
        self._buyuk = False
        self._tam_ekran_geo = None
        self._tam_ekran_mini = False
        self._tam_ekran_token = 0
        self._hover_t = QTimer(self); self._hover_t.setSingleShot(True); self._hover_t.setInterval(900)
        self._hover_t.timeout.connect(self._hover_kontrol_kapat)
        self.setObjectName("CanliMiniOynatici")
        self.setMinimumSize(280, 170)
        # Native MPV yüzeyi açıkken QSS'i yeniden uygulamak Windows'ta Qt'nin
        # native pencere/z-sırası katmanında çökmesine yol açabiliyor. Stil sabit;
        # mini çerçevesi paintEvent içinde çiziliyor.
        self.setStyleSheet(f"QFrame#CanliMiniOynatici{{background:{T.KART};border:0;}}")
        kok = QVBoxLayout(self); kok.setContentsMargins(0, 0, 0, 0); kok.setSpacing(0)
        self.baslik = QWidget(self); self.baslik.setFixedHeight(36)
        self.baslik.installEventFilter(self)
        bh = QHBoxLayout(self.baslik); bh.setContentsMargins(10, 0, 6, 0); bh.setSpacing(6)
        self.isaret = QLabel("●"); self.isaret.setStyleSheet(f"color:{T.CANLI};"); bh.addWidget(self.isaret)
        self.ad = QLabel("Canlı yayın"); self.ad.setStyleSheet(f"color:{T.YAZI}; font-weight:600;"); bh.addWidget(self.ad, 1)
        self.ad.installEventFilter(self)
        self.buyut = Dugme("", "hayalet", "external-link", 30, "Yayıncı sayfasını aç", self.baslik)
        self.buyut.clicked.connect(self.sayfaya_don); bh.addWidget(self.buyut)
        self.boyut = Dugme("", "hayalet", "maximize-2", 30, "Mini oynatıcıyı büyüt", self.baslik)
        self.boyut.clicked.connect(self.boyut_degistir); bh.addWidget(self.boyut)
        self.kapat = Dugme("", "hayalet", "x-circle", 30, "Videoyu kapat", self.baslik)
        self.kapat.clicked.connect(self.kapat_oynatici); bh.addWidget(self.kapat)
        kok.addWidget(self.baslik)
        self.video = CanliVideo(depo, kopru, self); kok.addWidget(self.video, 1)
        self.grip = QSizeGrip(self); self.grip.setStyleSheet(f"background:{T.YUKSELTILMIS};")
        self.grip.hide()
        self.hide()

    def detay_ata(self, sayfa, yuva):
        self.sayfa, self.yuva = sayfa, yuva

    def detay_gorunuyor(self):
        """Oynatıcıyı ayrıntı sayfasındaki yer tutucunun üzerine hizala."""
        if self.yuva is None or not self.pencere.mevcut == "yayinci": return
        self.mini = False; self._bicim_ata(); self.show()
        QTimer.singleShot(0, self.detay_yerles)

    def detay_yerles(self):
        if not self.isVisible() or self.mini or self.video.property("tamEkran") or self.yuva is None or not self.pencere.mevcut == "yayinci": return
        p = self.yuva.mapTo(self.pencere, QPoint(0, 0))
        self.setGeometry(p.x(), p.y(), self.yuva.width(), self.yuva.height())
        self.raise_()

    def mini_ac(self):
        """Sayfa değişirken oynatmayı kesmeden sağ alt köşede kompakt görünüme geç."""
        if not self.gizlenebilir_mi(): return
        self.mini = True; self._bicim_ata()
        self._buyuk = False; self.boyut.ikon_ata("maximize-2"); self.boyut.setToolTip("Mini oynatıcıyı büyüt")
        self.ad.setText(B.gosterim_adi(self.video.kanal))
        self.resize(420, 272)
        self._mini_koseye()
        self.show(); self.raise_()
        self._hover_t.start()
        QTimer.singleShot(0, self._mini_koseye)

    def _bicim_ata(self):
        self.baslik.setVisible(self.mini)
        self.grip.setVisible(self.mini)
        self.setMinimumSize(280, 170) if self.mini else self.setMinimumSize(0, 0)
        if self.layout() is not None:
            kenar = 1 if self.mini else 0
            self.layout().setContentsMargins(kenar, kenar, kenar, kenar)
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.mini: return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.CIZGI_GUCLU), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 11, 11)

    def _mini_koseye(self):
        if not self.mini or self.pencere.isMinimized() or self.video.property("tamEkran"): return
        kenar = 20
        w, h = self.width(), self.height()
        x = max(kenar, self.pencere.width() - w - kenar)
        y = max(kenar, self.pencere.height() - h - kenar)
        self.move(x, y); self.raise_(); self.grip.move(self.width() - 18, self.height() - 18)

    def sayfaya_don(self):
        ad = self.video.kanal
        if ad: self.pencere.gezin("yayinci", ad=ad)

    def boyut_degistir(self):
        self._buyuk = not self._buyuk
        self.resize(*(600, 385) if self._buyuk else (420, 272))
        self.boyut.ikon_ata("minimize-2" if self._buyuk else "maximize-2")
        self.boyut.setToolTip("Mini oynatıcıyı küçült" if self._buyuk else "Mini oynatıcıyı büyüt")
        self._mini_koseye()

    def tam_ekran_degisti(self, acik):
        """Tam ekran ana pencereyi büyütür; ana pencere katmanındaki video yüzeyini de eşleştir."""
        self._tam_ekran_token += 1
        token = self._tam_ekran_token
        if acik:
            self._tam_ekran_geo = self.geometry()
            self._tam_ekran_mini = self.mini
            self.setGeometry(self.pencere.rect())
            self.raise_()
            return
        QTimer.singleShot(0, lambda t=token: self._tam_ekran_geri_yerles(t))

    def _tam_ekran_geri_yerles(self, token):
        if token != self._tam_ekran_token or self._tam_ekran_geo is None: return
        g, self._tam_ekran_geo = self._tam_ekran_geo, None
        eski_mini, self._tam_ekran_mini = self._tam_ekran_mini, False
        if self.mini and eski_mini:
            self.setGeometry(g)
            self.raise_()
        elif self.mini:
            self._mini_koseye()
        else:
            self.detay_yerles()

    def kapat_oynatici(self):
        self._hover_t.stop(); self.video.kapat(); self.hide()

    def gizlenebilir_mi(self):
        return bool(self.video._istek and self.video.kanal and self.video.depo.canli_mi(self.video.kanal))

    def mousePressEvent(self, e):
        if self.mini and e.button() == Qt.LeftButton and e.position().y() <= self.baslik.height():
            self._surukleme = (e.globalPosition().toPoint(), self.pos()); e.accept(); return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._surukleme is not None and e.buttons() & Qt.LeftButton:
            bas, pos = self._surukleme
            p = pos + (e.globalPosition().toPoint() - bas)
            x = min(max(0, p.x()), max(0, self.pencere.width() - self.width()))
            y = min(max(0, p.y()), max(0, self.pencere.height() - self.height()))
            self.move(x, y); e.accept(); return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._surukleme = None
        super().mouseReleaseEvent(e)

    def enterEvent(self, e):
        super().enterEvent(e)
        if self.mini:
            self._hover_t.stop(); self.baslik.show(); self.grip.show(); self.raise_()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        if self.mini: self._hover_t.start()

    def _hover_kontrol_kapat(self):
        if self.mini and not self.underMouse():
            self.baslik.hide(); self.grip.hide()

    def eventFilter(self, o, e):
        if self.mini and o in (self.baslik, self.ad):
            if e.type() == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
                self._surukleme = (e.globalPosition().toPoint(), self.pos()); return True
            if e.type() == QEvent.MouseMove and self._surukleme is not None and e.buttons() & Qt.LeftButton:
                bas, pos = self._surukleme; p = pos + (e.globalPosition().toPoint() - bas)
                x = min(max(0, p.x()), max(0, self.pencere.width() - self.width()))
                y = min(max(0, p.y()), max(0, self.pencere.height() - self.height()))
                self.move(x, y); return True
            if e.type() == QEvent.MouseButtonRelease:
                self._surukleme = None; return True
        return super().eventFilter(o, e)
