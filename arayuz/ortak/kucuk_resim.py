"""Küçük resim yükleyici (bellek): büyük resimler (kapak 1080x1920 vb.) tam boy açılmaz; QImageReader ölçekli çözer (JPEG'de hızlı + az bellek).
Sonuçlar küçük bir LRU önbellekte (en çok ~8 MB) tutulur. `iste()` iş parçacığında yükler, arayüz donmaz."""
from __future__ import annotations

import os
from collections import OrderedDict

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap

LIMIT_BAYT = 8 * 1024 * 1024
_onbellek: "OrderedDict[tuple, QPixmap]" = OrderedDict()
_bayt = [0]


def goruntu(yol, w, h, kapla=True):
    """QImage döner (iş parçacığından da çağrılabilir); yoksa/bozuksa boş QImage."""
    try:
        if not yol or not os.path.isfile(str(yol)):
            return QImage()
        r = QImageReader(str(yol)); r.setAutoTransform(True)
        s = r.size()
        if s.isValid() and s.width() > 0 and s.height() > 0:
            f = max(w / s.width(), h / s.height()) if kapla else min(w / s.width(), h / s.height())
            if f < 1:
                r.setScaledSize(QSize(max(1, round(s.width() * f)), max(1, round(s.height() * f))))
        im = r.read()
        if im.isNull():
            return QImage()
        return im
    except Exception:       # noqa
        return QImage()


def _koy(anahtar, pm):
    _onbellek[anahtar] = pm; _bayt[0] += pm.width() * pm.height() * 4
    while _bayt[0] > LIMIT_BAYT and len(_onbellek) > 1:
        _, eski = _onbellek.popitem(last=False); _bayt[0] -= eski.width() * eski.height() * 4


def _anahtar(yol, w, h, kapla):
    try:
        mt = os.stat(str(yol)).st_mtime_ns
    except OSError:
        mt = 0
    return (str(yol), mt, w, h, kapla)


def onbellekte(yol, w, h, kapla=True):
    k = _anahtar(yol, w, h, kapla); pm = _onbellek.get(k)
    if pm is not None:
        _onbellek.move_to_end(k)
    return pm


def pixmap(yol, w, h, kapla=True):
    """Eşzamanlı (küçük boyda hızlı) — önbellekli. Yoksa None."""
    pm = onbellekte(yol, w, h, kapla)
    if pm is not None:
        return pm
    im = goruntu(yol, w, h, kapla)
    if im.isNull():
        return None
    pm = QPixmap.fromImage(im).scaled(w, h, Qt.KeepAspectRatioByExpanding if kapla else Qt.KeepAspectRatio, Qt.SmoothTransformation)
    _koy(_anahtar(yol, w, h, kapla), pm)
    return pm


class _Is(QRunnable):
    def __init__(self, dag, yol, w, h, kapla):
        super().__init__(); self.dag, self.a = dag, (yol, w, h, kapla)

    def run(self):
        im = goruntu(*self.a)
        try:
            self.dag.bitti.emit(self.a, im)
        except RuntimeError:
            pass


class _Dagitici(QObject):
    bitti = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.bitti.connect(self._al)
        self.havuz = QThreadPool(self); self.havuz.setMaxThreadCount(1)
        self.bekleyen: dict[tuple, list] = {}

    def _al(self, a, im):
        yol, w, h, kapla = a
        pm = None
        if not im.isNull():
            pm = QPixmap.fromImage(im).scaled(w, h, Qt.KeepAspectRatioByExpanding if kapla else Qt.KeepAspectRatio, Qt.SmoothTransformation)
            _koy(_anahtar(yol, w, h, kapla), pm)
        for hedef, cb in self.bekleyen.pop(a, []):
            if hedef is None or shiboken6.isValid(hedef):
                try: cb(pm)
                except Exception: pass


_dag = [None]


def iste(yol, w, h, cb, hedef=None, kapla=True):
    """Önbellekteyse cb(pixmap) hemen çağrılır; değilse iş parçacığında yüklenip cb(pixmap | None) sonra çağrılır.
    hedef: silinmişse cb çağrılmaz."""
    pm = onbellekte(yol, w, h, kapla)
    if pm is not None:
        cb(pm); return
    if not yol or not os.path.isfile(str(yol)):
        cb(None); return
    if _dag[0] is None:
        _dag[0] = _Dagitici()
    d = _dag[0]; a = (str(yol), w, h, kapla)
    if a in d.bekleyen:
        d.bekleyen[a].append((hedef, cb)); return
    d.bekleyen[a] = [(hedef, cb)]
    d.havuz.start(_Is(d, *a))
