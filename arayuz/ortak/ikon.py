"""Lucide stili SVG ikonlar: ikon("zap", 16, tema.SARI) -> QIcon; piksel("zap",16,renk) -> QPixmap."""
from pathlib import Path
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

KLASOR = Path(__file__).resolve().parent.parent / "ikonlar"
_onbellek = {}

def _svg(ad, renk):
    yol = KLASOR / f"{ad}.svg"
    if not yol.exists():
        yol = KLASOR / "info.svg"
    return yol.read_text().replace("currentColor", renk)

def piksel(ad, boyut=16, renk="#F2F5F7", dosya=None, dpr=None):
    anahtar = (ad, boyut, str(renk), dosya, dpr)
    if anahtar in _onbellek: return _onbellek[anahtar]
    if dpr is None:
        s = QGuiApplication.primaryScreen(); dpr = s.devicePixelRatio() if s else 1.0
    if dosya:
        veri = Path(dosya).read_bytes()
    else:
        veri = _svg(ad, str(renk)).encode()
    r = QSvgRenderer(QByteArray(veri))
    pm = QPixmap(int(boyut * dpr), int(boyut * dpr)); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); r.render(p); p.end()
    pm.setDevicePixelRatio(dpr)
    _onbellek[anahtar] = pm
    return pm

def ikon(ad, boyut=16, renk="#F2F5F7"):
    return QIcon(piksel(ad, boyut, renk))

def rozet_piksel(tur, boyut=16):
    yol = KLASOR / "rozet" / f"{tur}.svg"
    if not yol.exists(): yol = KLASOR / "rozet" / "bilinmeyen.svg"
    return piksel("", boyut, "", dosya=str(yol))
