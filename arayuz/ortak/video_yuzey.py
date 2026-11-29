"""Native alt pencere kullanmayan video yüzeyi (Olay Detay oynatıcısı).

NEDEN: QVideoWidget Qt6'da içinde bir QWindowContainer (yerel QVideoWindow = Wayland wl_subsurface) taşır. Tam ekran geçişinde ana pencere
yüzeyi yeniden kurulurken bu alt yüzey ebeveynsiz kalınca "wl_subsurface: error 0: no parent" -> bağlantı ölümcül kopar (Python'dan
yakalanamaz). Bu yüzden TASARIMLA önlenir: QQuickWidget + QML VideoOutput. QQuickWidget RHI ile dokuya çizer ve ana pencerenin kendi
yüzeyine karıştırılır (yerel pencere/alt yüzey YOK); donanım çözülmüş kareler VideoOutput'ta GPU yolundan (CPU kopyası yok) gider.
API: .cikis -> QMediaPlayer.setVideoOutput'a verilecek nesne.
"""
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Qt
from PySide6.QtQuickWidgets import QQuickWidget


class VideoYuzey(QQuickWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self.setAttribute(Qt.WA_NativeWindow, False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("video_yuzey.qml"))))
        koku = self.rootObject()
        self.cikis = koku.findChild(QObject, "vo") if koku is not None else None
        if self.cikis is None:
            raise RuntimeError("video yüzeyi (QML VideoOutput) yüklenemedi: " + "; ".join(e.toString() for e in self.errors()))
